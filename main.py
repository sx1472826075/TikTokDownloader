from argparse import ArgumentParser
from asyncio import CancelledError
from asyncio import run

from src.application import TikTokDownloader


async def main():
    parser = ArgumentParser(description="DouK-Downloader")
    parser.add_argument(
        "--cli",
        action="store_true",
        help="启动原终端交互模式",
    )
    parser.add_argument(
        "--host",
        default=None,
        help="Web 服务监听地址，默认使用项目配置",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Web 服务端口，默认使用项目配置",
    )
    args = parser.parse_args()
    async with TikTokDownloader() as downloader:
        try:
            if args.cli:
                await downloader.run()
            else:
                kwargs = {}
                if args.host:
                    kwargs["host"] = args.host
                if args.port:
                    kwargs["port"] = args.port
                await downloader.run_web_service(**kwargs)
        except (
                KeyboardInterrupt,
                CancelledError,
        ):
            return


if __name__ == "__main__":
    run(main())
