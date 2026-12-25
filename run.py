import argparse, getpass, os
import uvicorn


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--admin", metavar="NAME")
    args = parser.parse_args()
    if args.admin:
        os.environ.pop("STUDIO_HOST", None)
        from studio import Session, db, accounts

        with Session(db) as s:
            if accounts.enabled(s):
                raise SystemExit("已启用账号，请从管理员页面添加用户")
            password = getpass.getpass("管理员密码，至少 12 个字符 ")
            if not 12 <= len(password) <= 160 or password != getpass.getpass(
                "请再次输入 "
            ):
                raise SystemExit("密码长度不符或两次输入不一致")
            accounts.insert(
                s,
                accounts.Create(name=args.admin, password=password, role="admin"),
                "local",
            )
            print("已启用团队登录")
    else:
        uvicorn.run(
            "studio:app",
            host="0.0.0.0"
            if os.getenv("STUDIO_CONTAINER") == "team" and os.getenv("STUDIO_HOST")
            else "127.0.0.1",
            port=8765,
        )


if __name__ == "__main__":
    main()
