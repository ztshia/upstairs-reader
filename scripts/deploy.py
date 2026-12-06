# -*- coding: utf-8 -*-
"""把当前工作区发布的镜像构建并上线到 NUC 上的 docker-compose 部署。

部署拓扑（2026-11 现状）：
    NUC 10.1.1.4:22 (ztshia)  →  /home/ztshia/docker/reader
    容器 upstairs-rss，compose 用镜像 ztshia/upstairs-reader:latest
    公网 https://read.upstairs.cn  →  EdgeOne →  端口转发  →  NUC:5321

因为镜像是 `COPY . .` 打进容器的，改完代码必须重新构建 + 重建容器才生效。

用法：
    python scripts/deploy.py                 # 打包 → 上传 → 构建 → 上线 → 校验
    python scripts/deploy.py --dry-run       # 只打包并打印将要执行的命令
    python scripts/deploy.py --no-restart    # 只构建镜像，不重建容器
    python scripts/deploy.py --rollback 2026-11-14   # 回滚到指定日期标签

依赖：paramiko（pip install paramiko），且本机能 SSH 到目标主机。
"""

import argparse
import os
import sys
import tarfile
import time

DEFAULT_HOST = os.environ.get("READER_HOST", "10.1.1.4")
DEFAULT_USER = os.environ.get("READER_USER", "ztshia")
DEFAULT_PASSWORD = os.environ.get("READER_PASSWORD", "chanel")
REMOTE_DIR = "/home/ztshia/docker/reader"
IMAGE = "ztshia/upstairs-reader"
SITE_URL = "https://read.upstairs.cn"

# 打进构建上下文的东西；data/ audio_cache/ 等运行时目录必须排除，否则会把线上数据库卷进去。
# frontend/ 是前端源码：Dockerfile 第一阶段要 npm ci + vite build，缺了它就构建不出来。
INCLUDE = ["app.py", "templates", "static", "frontend", "requirements.txt", "Dockerfile", "voice_reference.wav"]
EXCLUDE_DIRS = {"data", "audio_cache", "screenshot", "screenshots", ".git", ".workbuddy",
                "__pycache__", "node_modules", ".temp"}


def project_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def make_tarball(dest: str) -> str:
    root = project_root()

    def flt(info: tarfile.TarInfo):
        parts = info.name.split("/")
        if any(p in EXCLUDE_DIRS for p in parts):
            return None
        if info.name.endswith((".log", ".db", ".db-wal", ".db-shm", ".pyc")):
            return None
        return info

    with tarfile.open(dest, "w:gz") as tar:
        for item in INCLUDE:
            path = os.path.join(root, item)
            if not os.path.exists(path):
                print(f"  ! 跳过不存在的 {item}")
                continue
            tar.add(path, arcname=item, filter=flt)
    return dest


class Remote:
    def __init__(self, host, port, user, password):
        import paramiko

        self.c = paramiko.SSHClient()
        self.c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        self.c.connect(host, port=port, username=user, password=password, timeout=15)
        self.sftp = self.c.open_sftp()

    def run(self, cmd, timeout=600, quiet=False):
        _, out, err = self.c.exec_command(cmd, timeout=timeout)
        o = out.read().decode(errors="replace")
        e = err.read().decode(errors="replace")
        if not quiet:
            if o.strip():
                print(o.rstrip())
            if e.strip():
                print("[stderr]", e.rstrip()[:800])
        return o, e

    def put(self, local, remote):
        self.sftp.put(local, remote)

    def close(self):
        try:
            self.sftp.close()
        finally:
            self.c.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--port", type=int, default=22)
    ap.add_argument("--user", default=DEFAULT_USER)
    ap.add_argument("--password", default=DEFAULT_PASSWORD)
    ap.add_argument("--tag", default=time.strftime("%Y-%m-%d"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-restart", action="store_true")
    ap.add_argument("--rollback", metavar="TAG", help="回滚到指定镜像标签后退出")
    ap.add_argument("--push", action="store_true", help="构建后把镜像推送到 Docker Hub")
    args = ap.parse_args()

    tmpdir = os.environ.get("TMPDIR", "/var/tmp")  # 本机 /tmp 是 10M tmpfs，放不下源码包
    tar_path = os.path.join(tmpdir, "reader-src.tar.gz")

    if args.rollback:
        print(f"== 回滚到 {IMAGE}:{args.rollback} ==")
        r = Remote(args.host, args.port, args.user, args.password)
        r.run(f"cd {REMOTE_DIR} && docker tag {IMAGE}:{args.rollback} {IMAGE}:latest && docker compose up -d")
        r.close()
        return 0

    print(f"== 打包 {tar_path} ==")
    make_tarball(tar_path)
    print(f"   {os.path.getsize(tar_path)/1024/1024:.1f} MB")

    build_cmd = (f"cd {REMOTE_DIR}/build && docker build --pull "
                 f"-t {IMAGE}:{args.tag} -t {IMAGE}:latest .")

    if args.dry_run:
        print("\n将执行：")
        print(f"  sftp put {tar_path} → /tmp/reader-src.tar.gz")
        print(f"  rm -rf {REMOTE_DIR}/build && mkdir -p {REMOTE_DIR}/build")
        print(f"  tar xzf /tmp/reader-src.tar.gz -C {REMOTE_DIR}/build")
        print(f"  {build_cmd}")
        if not args.no_restart:
            print(f"  cd {REMOTE_DIR} && docker compose up -d")
        return 0

    r = Remote(args.host, args.port, args.user, args.password)
    try:
        print("== 上传 ==")
        r.put(tar_path, "/tmp/reader-src.tar.gz")
        r.run(f"rm -rf {REMOTE_DIR}/build && mkdir -p {REMOTE_DIR}/build && "
              f"tar xzf /tmp/reader-src.tar.gz -C {REMOTE_DIR}/build", quiet=True)

        print(f"== 构建 {IMAGE}:{args.tag}（约 1 分钟）==")
        o, e = r.run(build_cmd, timeout=1800)
        # buildkit 的 stderr 里成功时也有 "DONE"，必须显式抓失败标记，否则构建失败也会被当成成功。
        if "failed to build" in e or "ERROR: process" in e or "did not complete successfully" in e:
            print("构建失败，检查上面的日志")
            return 1
        o, _ = r.run(f'docker image inspect {IMAGE}:{args.tag} --format "{{{{.Id}}}}"', quiet=True)
        if not o.strip():
            print(f"构建后找不到 {IMAGE}:{args.tag}")
            return 1
        print(f"   镜像 {o.strip()[:19]}")

        if args.push:
            print(f"== 推送 Docker Hub ==")
            r.run(f"docker push {IMAGE}:{args.tag} && docker push {IMAGE}:latest", timeout=1800)

        if args.no_restart:
            print("== 已构建，未重启（--no-restart）==")
            return 0

        print("== 重建容器 ==")
        # compose 只比较服务配置、不比较镜像 ID：只改 latest 标签时 up -d 会报 "Running" 而不换容器，
        # 所以必须 --force-recreate，否则线上跑的还是旧镜像。
        r.run(f"cd {REMOTE_DIR} && "
              f"grep -q SITE_URL docker-compose.yml || "
              f"sed -i '/DB_PATH=\\/data\\/rss.db/a\\      - SITE_URL={SITE_URL}' docker-compose.yml; "
              f"docker compose up -d --force-recreate")

        print("== 等待健康检查 ==")
        for _ in range(20):
            time.sleep(3)
            o, _ = r.run('docker ps --filter name=upstairs-rss --format "{{.Status}}"', quiet=True)
            if "healthy" in o:
                print("   容器 healthy")
                break
        else:
            print("   ! 60s 内未变为 healthy，请手动检查 docker logs upstairs-rss")
            return 1

        print("== 站内校验 ==")
        r.run('curl -s localhost:5321/people/zhengtu | '
              'grep -o "canonical\\" href=\\"[^\\"]*" | head -1; '
              'curl -s -o /dev/null -w "people:%{http_code} " localhost:5321/people/zhengtu; '
              'curl -s -o /dev/null -w "sitemap:%{http_code} " localhost:5321/sitemap.xml; '
              'curl -s -o /dev/null -w "robots:%{http_code}\\n" localhost:5321/robots.txt')
    finally:
        r.close()

    print(f"\n完成。回滚：python scripts/deploy.py --rollback <上一个日期标签>")
    return 0


if __name__ == "__main__":
    sys.exit(main())
