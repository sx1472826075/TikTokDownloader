from asyncio import Lock, create_task, to_thread
from textwrap import dedent
from time import time
from typing import TYPE_CHECKING
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field
from uvicorn import Config, Server

from ..custom import (
    __VERSION__,
    REPOSITORY,
    SERVER_HOST,
    SERVER_PORT,
    VERSION_BETA,
    is_valid_token,
)
from ..models import (
    Account,
    AccountTiktok,
    Comment,
    DataResponse,
    Detail,
    DetailTikTok,
    GeneralSearch,
    Live,
    LiveSearch,
    LiveTikTok,
    Mix,
    MixTikTok,
    Reply,
    Settings,
    ShortUrl,
    UrlResponse,
    UserSearch,
    VideoSearch,
)
from ..translation import _
from .main_terminal import TikTok
from .web_index import WEB_INDEX_HTML

if TYPE_CHECKING:
    from ..config import Parameter
    from ..manager import Database

__all__ = ["APIServer"]


class WebSettings(BaseModel):
    cookie: str | None = None
    cookie_tiktok: str | None = None
    youtube_cookie: str | None = None
    youtube_search_count: int | None = Field(default=None, ge=1, le=10)
    root: str | None = None
    folder_name: str | None = None


class DouyinParseRequest(BaseModel):
    text: str


class DouyinDownloadRequest(BaseModel):
    detail_id: str


class YouTubeSearchRequest(BaseModel):
    keyword: str
    count: int | None = Field(default=None, ge=1, le=10)


class WebDownloadProgress:
    def __init__(self, job: dict):
        self.job = job
        self.index = 0

    def __enter__(self):
        self.job["stage"] = "下载文件"
        self.job["message"] = "正在下载文件..."
        self.job["updated_at"] = time()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.refresh()
        return False

    def add_task(
        self,
        description: str,
        total: int | None = None,
        completed: int = 0,
    ) -> int:
        self.index += 1
        task_id = self.index
        self.job["tasks"][task_id] = {
            "id": task_id,
            "description": description,
            "total": total or 0,
            "completed": completed,
            "percent": self.calculate_percent(completed, total or 0),
            "status": "downloading",
        }
        self.job["current"] = description
        self.refresh()
        return task_id

    def update(self, task_id: int, advance: int = 0, **kwargs) -> None:
        if task := self.job["tasks"].get(task_id):
            task["completed"] += advance or 0
            if kwargs.get("completed") is not None:
                task["completed"] = kwargs["completed"]
            if kwargs.get("total") is not None:
                task["total"] = kwargs["total"] or 0
            task["percent"] = self.calculate_percent(
                task["completed"],
                task["total"],
            )
            self.job["current"] = task["description"]
        self.refresh()

    def remove_task(self, task_id: int) -> None:
        if task := self.job["tasks"].get(task_id):
            task["status"] = "completed"
            if task["total"]:
                task["completed"] = max(task["completed"], task["total"])
            task["percent"] = self.calculate_percent(
                task["completed"],
                task["total"],
            )
        self.refresh()

    def refresh(self) -> None:
        tasks = list(self.job.get("tasks", {}).values())
        known_tasks = [i for i in tasks if i.get("total")]
        total = sum(i["total"] for i in known_tasks)
        completed = sum(min(i["completed"], i["total"]) for i in known_tasks)
        self.job["total"] = total
        self.job["completed"] = completed
        self.job["percent"] = self.calculate_percent(completed, total)
        self.job["updated_at"] = time()

    @staticmethod
    def calculate_percent(completed: int, total: int) -> float:
        if not total:
            return 0
        return round(min(completed / total * 100, 100), 1)


def token_dependency(token: str = Header(None)):
    if not is_valid_token(token):
        raise HTTPException(
            status_code=403,
            detail=_("验证失败！"),
        )


class APIServer(TikTok):
    def __init__(
        self,
        parameter: "Parameter",
        database: "Database",
        server_mode: bool = True,
    ):
        super().__init__(
            parameter,
            database,
            server_mode,
        )
        self.server = None
        self.download_jobs = {}
        self.download_lock = Lock()

    async def handle_redirect(self, text: str, proxy: str = None) -> str:
        return await self.links.run(
            text,
            "",
            proxy,
        )

    async def handle_redirect_tiktok(self, text: str, proxy: str = None) -> str:
        return await self.links_tiktok.run(
            text,
            "",
            proxy,
        )

    async def parse_douyin_text(self, text: str) -> dict:
        if not text:
            raise HTTPException(status_code=400, detail="请先输入抖音作品链接")
        ids = await self.links.run(text, "detail")
        if not ids:
            ids = self.links.detail_id.findall(text)
        if not ids:
            raise HTTPException(status_code=400, detail="未能从输入内容中提取抖音作品 ID")
        root, params, logger = self.record.run(self.parameter)
        async with logger(root, console=self.console, **params) as record:
            data = await self._handle_detail(
                [ids[0]],
                False,
                record,
                api=True,
                source=False,
                cookie=self.parameter.cookie_str,
                proxy=self.parameter.proxy,
            )
        if not data:
            raise HTTPException(status_code=400, detail="解析失败，请检查链接或 Cookie")
        return self.format_douyin_video(data[0])

    async def start_douyin_download(self, detail_id: str) -> dict:
        if not detail_id:
            raise HTTPException(status_code=400, detail="缺少抖音作品 ID")
        job_id = uuid4().hex
        job = {
            "job_id": job_id,
            "detail_id": detail_id,
            "status": "queued",
            "stage": "等待下载",
            "message": "下载任务已创建",
            "created_at": time(),
            "updated_at": time(),
            "root": str(self.parameter.root.resolve()),
            "folder_name": self.parameter.folder_name,
            "tasks": {},
            "total": 0,
            "completed": 0,
            "percent": 0,
            "current": "",
        }
        self.download_jobs[job_id] = job
        create_task(self.run_douyin_download_job(job_id))
        return self.public_download_job(job)

    async def run_douyin_download_job(self, job_id: str) -> None:
        job = self.download_jobs[job_id]
        progress = WebDownloadProgress(job)
        async with self.download_lock:
            original_progress_factory = self.downloader.general_progress_object
            self.downloader.general_progress_object = lambda: progress
            try:
                self.update_download_job(
                    job,
                    status="running",
                    stage="解析作品",
                    message="正在获取抖音作品信息...",
                )
                root, params, logger = self.record.run(self.parameter)
                async with logger(root, console=self.console, **params) as record:
                    preview = await self._handle_detail(
                        [job["detail_id"]],
                        False,
                        record,
                        api=False,
                        source=False,
                        cookie=self.parameter.cookie_str,
                        proxy=self.parameter.proxy,
                    )
                if preview is None:
                    raise RuntimeError("下载失败，请检查链接或 Cookie")
                self.update_download_job(
                    job,
                    status="completed",
                    stage="下载完成",
                    message="下载完成",
                    preview=preview,
                )
                progress.refresh()
            except Exception as e:
                self.update_download_job(
                    job,
                    status="failed",
                    stage="下载失败",
                    message=str(e),
                    error=str(e),
                )
            finally:
                self.downloader.general_progress_object = original_progress_factory

    def get_download_job(self, job_id: str) -> dict:
        if job := self.download_jobs.get(job_id):
            return self.public_download_job(job)
        raise HTTPException(status_code=404, detail="下载任务不存在或已过期")

    @staticmethod
    def update_download_job(job: dict, **updates) -> None:
        job.update(updates)
        job["updated_at"] = time()

    @staticmethod
    def public_download_job(job: dict) -> dict:
        data = job.copy()
        data["tasks"] = list(job.get("tasks", {}).values())
        return data

    async def search_youtube(self, keyword: str, count: int | None = None) -> list[dict]:
        keyword = (keyword or "").strip()
        if not keyword:
            raise HTTPException(status_code=400, detail="没有可用于搜索的标题")
        count = count or self.parameter.youtube_search_count
        count = min(max(count, 1), 10)
        try:
            import yt_dlp
        except ImportError as e:
            raise HTTPException(
                status_code=500,
                detail="缺少 yt-dlp 依赖，请先安装项目依赖或重新打包",
            ) from e

        def run_search():
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
            }
            if self.parameter.youtube_cookie:
                headers["Cookie"] = self.parameter.youtube_cookie
            ydl_opts = {
                "quiet": True,
                "no_warnings": True,
                "force_ipv4": True,
                "ignoreerrors": True,
                "extract_flat": "in_playlist",
                "http_headers": headers,
            }
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                result = ydl.extract_info(f"ytsearch{count}:{keyword}", download=False)
            entries = [i for i in (result or {}).get("entries", []) if i]
            return [self.format_youtube_video(i) for i in entries[:count]]

        try:
            return await to_thread(run_search)
        except Exception as e:
            raise HTTPException(
                status_code=400,
                detail=f"YouTube 搜索失败：{e}",
            ) from e

    def get_web_settings(self) -> dict:
        settings = self.parameter.get_settings_data()
        return {
            "cookie": settings.get("cookie", ""),
            "cookie_tiktok": settings.get("cookie_tiktok", ""),
            "youtube_cookie": settings.get("youtube_cookie", ""),
            "youtube_search_count": settings.get("youtube_search_count", 5),
            "root": settings.get("root", ""),
            "folder_name": settings.get("folder_name", "Download"),
        }

    async def update_web_settings(self, extract: WebSettings) -> dict:
        settings = self.parameter.get_settings_data()
        updates = extract.model_dump(exclude_unset=True)
        for key, value in updates.items():
            if value is not None:
                settings[key] = value
        await self.parameter.set_settings_data(settings)
        TikTok.__init__(self, self.parameter, self.database, True)
        return self.get_web_settings()

    @staticmethod
    def format_douyin_video(data: dict) -> dict:
        cover = data.get("static_cover") or data.get("dynamic_cover") or ""
        downloads = data.get("downloads") or []
        if not cover and downloads:
            first = downloads[0]
            cover = first if isinstance(first, str) else ""
        return data | {
            "title": data.get("desc") or data.get("id") or "",
            "cover": cover,
        }

    @staticmethod
    def format_youtube_video(data: dict) -> dict:
        thumbnails = data.get("thumbnails")
        thumbnail = ""
        if isinstance(thumbnails, list) and thumbnails:
            thumbnail = thumbnails[-1].get("url", "")
        thumbnail = thumbnail or data.get("thumbnail", "")
        video_id = data.get("id", "")
        url = data.get("url") or (
            f"https://www.youtube.com/watch?v={video_id}" if video_id else ""
        )
        if url and url.startswith("/"):
            url = f"https://www.youtube.com{url}"
        return {
            "title": data.get("title", "未知标题"),
            "id": video_id,
            "url": url,
            "thumbnail": thumbnail,
        }

    async def run_server(
        self,
        host=SERVER_HOST,
        port=SERVER_PORT,
        log_level="info",
    ):
        self.server = FastAPI(
            debug=VERSION_BETA,
            title="DouK-Downloader",
            version=__VERSION__,
        )
        self.setup_routes()
        config = Config(
            self.server,
            host=host,
            port=port,
            log_level=log_level,
        )
        server = Server(config)
        await server.serve()

    def setup_routes(self):
        @self.server.get(
            "/",
            summary=_("访问 Web 管理页面"),
            description=_("打开 DouK-Downloader Web 管理页面"),
            tags=[_("项目")],
            response_class=HTMLResponse,
        )
        async def index():
            return HTMLResponse(WEB_INDEX_HTML)

        @self.server.get(
            "/github",
            summary=_("访问项目 GitHub 仓库"),
            description=_("重定向至项目 GitHub 仓库主页"),
            tags=[_("项目")],
        )
        async def github():
            return RedirectResponse(url=REPOSITORY)

        @self.server.get(
            "/web/settings",
            summary="获取网页管理配置",
            tags=["Web UI"],
        )
        async def get_web_settings():
            return self.get_web_settings()

        @self.server.post(
            "/web/settings",
            summary="保存网页管理配置",
            tags=["Web UI"],
        )
        async def set_web_settings(extract: WebSettings):
            return await self.update_web_settings(extract)

        @self.server.post(
            "/web/douyin/parse",
            summary="解析抖音作品链接",
            tags=["Web UI"],
        )
        async def parse_douyin(extract: DouyinParseRequest):
            return await self.parse_douyin_text(extract.text)

        @self.server.post(
            "/web/douyin/download",
            summary="下载抖音作品",
            tags=["Web UI"],
        )
        async def download_douyin(extract: DouyinDownloadRequest):
            return await self.start_douyin_download(extract.detail_id)

        @self.server.get(
            "/web/downloads/{job_id}",
            summary="获取下载进度",
            tags=["Web UI"],
        )
        async def get_download_progress(job_id: str):
            return self.get_download_job(job_id)

        @self.server.post(
            "/web/youtube/search",
            summary="按标题搜索 YouTube",
            tags=["Web UI"],
        )
        async def search_youtube(extract: YouTubeSearchRequest):
            return {
                "keyword": extract.keyword,
                "results": await self.search_youtube(extract.keyword, extract.count),
            }

        @self.server.get(
            "/token",
            summary=_("测试令牌有效性"),
            description=_(
                dedent("""
                项目默认无需令牌；公开部署时，建议设置令牌以防止恶意请求！
                
                令牌设置位置：`src/custom/function.py` - `is_valid_token()`
                """)
            ),
            tags=[_("项目")],
            response_model=DataResponse,
        )
        async def handle_test(token: str = Depends(token_dependency)):
            return DataResponse(
                message=_("验证成功！"),
                data=None,
                params=None,
            )

        @self.server.post(
            "/settings",
            summary=_("更新项目全局配置"),
            description=_(
                dedent("""
                更新项目配置文件 settings.json
                
                仅需传入需要更新的配置参数
                
                返回更新后的全部配置参数
                """)
            ),
            tags=[_("配置")],
            response_model=Settings,
        )
        async def handle_settings(
            extract: Settings, token: str = Depends(token_dependency)
        ):
            await self.parameter.set_settings_data(extract.model_dump())
            return Settings(**self.parameter.get_settings_data())

        @self.server.get(
            "/settings",
            summary=_("获取项目全局配置"),
            description=_("返回项目全部配置参数"),
            tags=[_("配置")],
            response_model=Settings,
        )
        async def get_settings(token: str = Depends(token_dependency)):
            return Settings(**self.parameter.get_settings_data())

        @self.server.post(
            "/douyin/share",
            summary=_("获取分享链接重定向的完整链接"),
            description=_(
                dedent("""
                **参数**:
                
                - **text**: 包含分享链接的字符串；必需参数
                - **proxy**: 代理；可选参数
                """)
            ),
            tags=[_("抖音")],
            response_model=UrlResponse,
        )
        async def handle_share(
            extract: ShortUrl, token: str = Depends(token_dependency)
        ):
            if url := await self.handle_redirect(extract.text, extract.proxy):
                return UrlResponse(
                    message=_("请求链接成功！"),
                    url=url,
                    params=extract.model_dump(),
                )
            return UrlResponse(
                message=_("请求链接失败！"),
                url=None,
                params=extract.model_dump(),
            )

        @self.server.post(
            "/douyin/detail",
            summary=_("获取单个作品数据"),
            description=_(
                dedent("""
                **参数**:
                
                - **cookie**: 抖音 Cookie；可选参数
                - **proxy**: 代理；可选参数
                - **source**: 是否返回原始响应数据；可选参数，默认值：False
                - **detail_id**: 抖音作品 ID；必需参数
                """)
            ),
            tags=[_("抖音")],
            response_model=DataResponse,
        )
        async def handle_detail(
            extract: Detail, token: str = Depends(token_dependency)
        ):
            return await self.handle_detail(extract, False)

        @self.server.post(
            "/douyin/account",
            summary=_("获取账号作品数据"),
            description=_(
                dedent("""
                **参数**:
                
                - **cookie**: 抖音 Cookie；可选参数
                - **proxy**: 代理；可选参数
                - **source**: 是否返回原始响应数据；可选参数，默认值：False
                - **sec_user_id**: 抖音账号 sec_uid；必需参数
                - **tab**: 账号页面类型；可选参数，默认值：`post`
                - **earliest**: 作品最早发布日期；可选参数
                - **latest**: 作品最晚发布日期；可选参数
                - **pages**: 最大请求次数，仅对请求账号喜欢页数据有效；可选参数
                - **cursor**: 可选参数
                - **count**: 可选参数
                """)
            ),
            tags=[_("抖音")],
            response_model=DataResponse,
        )
        async def handle_account(
            extract: Account, token: str = Depends(token_dependency)
        ):
            return await self.handle_account(extract, False)

        @self.server.post(
            "/douyin/mix",
            summary=_("获取合集作品数据"),
            description=_(
                dedent("""
                **参数**:
                
                - **cookie**: 抖音 Cookie；可选参数
                - **proxy**: 代理；可选参数
                - **source**: 是否返回原始响应数据；可选参数，默认值：False
                - **mix_id**: 抖音合集 ID
                - **detail_id**: 属于合集的抖音作品 ID
                - **cursor**: 可选参数
                - **count**: 可选参数
                
                **`mix_id` 和 `detail_id` 二选一，只需传入其中之一即可**
                """)
            ),
            tags=[_("抖音")],
            response_model=DataResponse,
        )
        async def handle_mix(extract: Mix, token: str = Depends(token_dependency)):
            is_mix, id_ = self.generate_mix_params(
                extract.mix_id,
                extract.detail_id,
            )
            if not isinstance(is_mix, bool):
                return DataResponse(
                    message=_("参数错误！"),
                    data=None,
                    params=extract.model_dump(),
                )
            if data := await self.deal_mix_detail(
                is_mix,
                id_,
                api=True,
                source=extract.source,
                cookie=extract.cookie,
                proxy=extract.proxy,
                cursor=extract.cursor,
                count=extract.count,
            ):
                return self.success_response(extract, data)
            return self.failed_response(extract)

        @self.server.post(
            "/douyin/live",
            summary=_("获取直播数据"),
            description=_(
                dedent("""
                **参数**:
                
                - **cookie**: 抖音 Cookie；可选参数
                - **proxy**: 代理；可选参数
                - **source**: 是否返回原始响应数据；可选参数，默认值：False
                - **web_rid**: 抖音直播 web_rid
                """)
            ),
            tags=[_("抖音")],
            response_model=DataResponse,
        )
        async def handle_live(extract: Live, token: str = Depends(token_dependency)):
            # if self.check_live_params(
            #     extract.web_rid,
            #     extract.room_id,
            #     extract.sec_user_id,
            # ):
            #     if data := await self.handle_live(
            #         extract,
            #     ):
            #         return self.success_response(extract, data[0])
            #     return self.failed_response(extract)
            # return DataResponse(
            #     message=_("参数错误！"),
            #     data=None,
            #     params=extract.model_dump(),
            # )
            if data := await self.handle_live(
                extract,
            ):
                return self.success_response(extract, data[0])
            return self.failed_response(extract)

        @self.server.post(
            "/douyin/comment",
            summary=_("获取作品评论数据"),
            description=_(
                dedent("""
                **参数**:
                
                - **cookie**: 抖音 Cookie；可选参数
                - **proxy**: 代理；可选参数
                - **source**: 是否返回原始响应数据；可选参数，默认值：False
                - **detail_id**: 抖音作品 ID；必需参数
                - **pages**: 最大请求次数；可选参数
                - **cursor**: 可选参数
                - **count**: 可选参数
                - **count_reply**: 可选参数
                - **reply**: 可选参数，默认值：False
                """)
            ),
            tags=[_("抖音")],
            response_model=DataResponse,
        )
        async def handle_comment(
            extract: Comment, token: str = Depends(token_dependency)
        ):
            if data := await self.comment_handle_single(
                extract.detail_id,
                cookie=extract.cookie,
                proxy=extract.proxy,
                source=extract.source,
                pages=extract.pages,
                cursor=extract.cursor,
                count=extract.count,
                count_reply=extract.count_reply,
                reply=extract.reply,
            ):
                return self.success_response(extract, data)
            return self.failed_response(extract)

        @self.server.post(
            "/douyin/reply",
            summary=_("获取评论回复数据"),
            description=_(
                dedent("""
                **参数**:
                
                - **cookie**: 抖音 Cookie；可选参数
                - **proxy**: 代理；可选参数
                - **source**: 是否返回原始响应数据；可选参数，默认值：False
                - **detail_id**: 抖音作品 ID；必需参数
                - **comment_id**: 评论 ID；必需参数
                - **pages**: 最大请求次数；可选参数
                - **cursor**: 可选参数
                - **count**: 可选参数
                """)
            ),
            tags=[_("抖音")],
            response_model=DataResponse,
        )
        async def handle_reply(extract: Reply, token: str = Depends(token_dependency)):
            if data := await self.reply_handle(
                extract.detail_id,
                extract.comment_id,
                cookie=extract.cookie,
                proxy=extract.proxy,
                pages=extract.pages,
                cursor=extract.cursor,
                count=extract.count,
                source=extract.source,
            ):
                return self.success_response(extract, data)
            return self.failed_response(extract)

        @self.server.post(
            "/douyin/search/general",
            summary=_("获取综合搜索数据"),
            description=_(
                dedent("""
                **参数**:
                
                - **cookie**: 抖音 Cookie；可选参数
                - **proxy**: 代理；可选参数
                - **source**: 是否返回原始响应数据；可选参数，默认值：False
                - **keyword**: 关键词；必需参数
                - **offset**: 起始页码；可选参数
                - **count**: 数据数量；可选参数
                - **pages**: 总页数；可选参数
                - **sort_type**: 排序依据；可选参数
                - **publish_time**: 发布时间；可选参数
                - **duration**: 视频时长；可选参数
                - **search_range**: 搜索范围；可选参数
                - **content_type**: 内容形式；可选参数
                
                **部分参数传入规则请查阅文档**: [参数含义](https://github.com/JoeanAmier/TikTokDownloader/wiki/Documentation#%E9%87%87%E9%9B%86%E6%90%9C%E7%B4%A2%E7%BB%93%E6%9E%9C%E6%95%B0%E6%8D%AE%E6%8A%96%E9%9F%B3)
                """)
            ),
            tags=[_("抖音")],
            response_model=DataResponse,
        )
        async def handle_search_general(
            extract: GeneralSearch, token: str = Depends(token_dependency)
        ):
            return await self.handle_search(extract)

        @self.server.post(
            "/douyin/search/video",
            summary=_("获取视频搜索数据"),
            description=_(
                dedent("""
                **参数**:
                
                - **cookie**: 抖音 Cookie；可选参数
                - **proxy**: 代理；可选参数
                - **source**: 是否返回原始响应数据；可选参数，默认值：False
                - **keyword**: 关键词；必需参数
                - **offset**: 起始页码；可选参数
                - **count**: 数据数量；可选参数
                - **pages**: 总页数；可选参数
                - **sort_type**: 排序依据；可选参数
                - **publish_time**: 发布时间；可选参数
                - **duration**: 视频时长；可选参数
                - **search_range**: 搜索范围；可选参数
                
                **部分参数传入规则请查阅文档**: [参数含义](https://github.com/JoeanAmier/TikTokDownloader/wiki/Documentation#%E9%87%87%E9%9B%86%E6%90%9C%E7%B4%A2%E7%BB%93%E6%9E%9C%E6%95%B0%E6%8D%AE%E6%8A%96%E9%9F%B3)
                """)
            ),
            tags=[_("抖音")],
            response_model=DataResponse,
        )
        async def handle_search_video(
            extract: VideoSearch, token: str = Depends(token_dependency)
        ):
            return await self.handle_search(extract)

        @self.server.post(
            "/douyin/search/user",
            summary=_("获取用户搜索数据"),
            description=_(
                dedent("""
                **参数**:
                
                - **cookie**: 抖音 Cookie；可选参数
                - **proxy**: 代理；可选参数
                - **source**: 是否返回原始响应数据；可选参数，默认值：False
                - **keyword**: 关键词；必需参数
                - **offset**: 起始页码；可选参数
                - **count**: 数据数量；可选参数
                - **pages**: 总页数；可选参数
                - **douyin_user_fans**: 粉丝数量；可选参数
                - **douyin_user_type**: 用户类型；可选参数
                
                **部分参数传入规则请查阅文档**: [参数含义](https://github.com/JoeanAmier/TikTokDownloader/wiki/Documentation#%E9%87%87%E9%9B%86%E6%90%9C%E7%B4%A2%E7%BB%93%E6%9E%9C%E6%95%B0%E6%8D%AE%E6%8A%96%E9%9F%B3)
                """)
            ),
            tags=[_("抖音")],
            response_model=DataResponse,
        )
        async def handle_search_user(
            extract: UserSearch, token: str = Depends(token_dependency)
        ):
            return await self.handle_search(extract)

        @self.server.post(
            "/douyin/search/live",
            summary=_("获取直播搜索数据"),
            description=_(
                dedent("""
                **参数**:
                
                - **cookie**: 抖音 Cookie；可选参数
                - **proxy**: 代理；可选参数
                - **source**: 是否返回原始响应数据；可选参数，默认值：False
                - **keyword**: 关键词；必需参数
                - **offset**: 起始页码；可选参数
                - **count**: 数据数量；可选参数
                - **pages**: 总页数；可选参数
                """)
            ),
            tags=[_("抖音")],
            response_model=DataResponse,
        )
        async def handle_search_live(
            extract: LiveSearch, token: str = Depends(token_dependency)
        ):
            return await self.handle_search(extract)

        @self.server.post(
            "/tiktok/share",
            summary=_("获取分享链接重定向的完整链接"),
            description=_(
                dedent("""
            **参数**:

            - **text**: 包含分享链接的字符串；必需参数
            - **proxy**: 代理；可选参数
            """)
            ),
            tags=["TikTok"],
            response_model=UrlResponse,
        )
        async def handle_share_tiktok(
            extract: ShortUrl, token: str = Depends(token_dependency)
        ):
            if url := await self.handle_redirect_tiktok(extract.text, extract.proxy):
                return UrlResponse(
                    message=_("请求链接成功！"),
                    url=url,
                    params=extract.model_dump(),
                )
            return UrlResponse(
                message=_("请求链接失败！"),
                url=None,
                params=extract.model_dump(),
            )

        @self.server.post(
            "/tiktok/detail",
            summary=_("获取单个作品数据"),
            description=_(
                dedent("""
                **参数**:

                - **cookie**: TikTok Cookie；可选参数
                - **proxy**: 代理；可选参数
                - **source**: 是否返回原始响应数据；可选参数，默认值：False
                - **detail_id**: TikTok 作品 ID；必需参数
                """)
            ),
            tags=["TikTok"],
            response_model=DataResponse,
        )
        async def handle_detail_tiktok(
            extract: DetailTikTok, token: str = Depends(token_dependency)
        ):
            return await self.handle_detail(extract, True)

        @self.server.post(
            "/tiktok/account",
            summary=_("获取账号作品数据"),
            description=_(
                dedent("""
                **参数**:

                - **cookie**: TikTok Cookie；可选参数
                - **proxy**: 代理；可选参数
                - **source**: 是否返回原始响应数据；可选参数，默认值：False
                - **sec_user_id**: TikTok 账号 secUid；必需参数
                - **tab**: 账号页面类型；可选参数，默认值：`post`
                - **earliest**: 作品最早发布日期；可选参数
                - **latest**: 作品最晚发布日期；可选参数
                - **pages**: 最大请求次数，仅对请求账号喜欢页数据有效；可选参数
                - **cursor**: 可选参数
                - **count**: 可选参数
                """)
            ),
            tags=["TikTok"],
            response_model=DataResponse,
        )
        async def handle_account_tiktok(
            extract: AccountTiktok, token: str = Depends(token_dependency)
        ):
            return await self.handle_account(extract, True)

        @self.server.post(
            "/tiktok/mix",
            summary=_("获取合辑作品数据"),
            description=_(
                dedent("""
                **参数**:

                - **cookie**: TikTok Cookie；可选参数
                - **proxy**: 代理；可选参数
                - **source**: 是否返回原始响应数据；可选参数，默认值：False
                - **mix_id**: TikTok 合集 ID；必需参数
                - **cursor**: 可选参数
                - **count**: 可选参数
                """)
            ),
            tags=["TikTok"],
            response_model=DataResponse,
        )
        async def handle_mix_tiktok(
            extract: MixTikTok, token: str = Depends(token_dependency)
        ):
            if data := await self.deal_mix_detail(
                True,
                extract.mix_id,
                api=True,
                source=extract.source,
                cookie=extract.cookie,
                proxy=extract.proxy,
                cursor=extract.cursor,
                count=extract.count,
            ):
                return self.success_response(extract, data)
            return self.failed_response(extract)

        @self.server.post(
            "/tiktok/live",
            summary=_("获取直播数据"),
            description=_(
                dedent("""
                **参数**:

                - **cookie**: TikTok Cookie；可选参数
                - **proxy**: 代理；可选参数
                - **source**: 是否返回原始响应数据；可选参数，默认值：False
                - **room_id**: TikTok 直播 room_id；必需参数
                """)
            ),
            tags=["TikTok"],
            response_model=DataResponse,
        )
        async def handle_live_tiktok(
            extract: Live, token: str = Depends(token_dependency)
        ):
            if data := await self.handle_live(
                extract,
                True,
            ):
                return self.success_response(extract, data[0])
            return self.failed_response(extract)

    async def handle_search(self, extract):
        if isinstance(
            data := await self.deal_search_data(
                extract,
                extract.source,
            ),
            list,
        ):
            return self.success_response(
                extract,
                *(data, None) if any(data) else (None, _("搜索结果为空！")),
            )
        return self.failed_response(extract)

    async def handle_detail(
        self,
        extract: Detail | DetailTikTok,
        tiktok=False,
    ):
        root, params, logger = self.record.run(self.parameter)
        async with logger(root, console=self.console, **params) as record:
            if data := await self._handle_detail(
                [extract.detail_id],
                tiktok,
                record,
                True,
                extract.source,
                extract.cookie,
                extract.proxy,
            ):
                return self.success_response(extract, data[0])
            return self.failed_response(extract)

    async def handle_account(
        self,
        extract: Account | AccountTiktok,
        tiktok=False,
    ):
        if data := await self.deal_account_detail(
            0,
            extract.sec_user_id,
            tab=extract.tab,
            earliest=extract.earliest,
            latest=extract.latest,
            pages=extract.pages,
            api=True,
            source=extract.source,
            cookie=extract.cookie,
            proxy=extract.proxy,
            tiktok=tiktok,
            cursor=extract.cursor,
            count=extract.count,
        ):
            return self.success_response(extract, data)
        return self.failed_response(extract)

    @staticmethod
    def success_response(
        extract,
        data: dict | list[dict],
        message: str = None,
    ):
        return DataResponse(
            message=message or _("获取数据成功！"),
            data=data,
            params=extract.model_dump(),
        )

    @staticmethod
    def failed_response(
        extract,
        message: str = None,
    ):
        return DataResponse(
            message=message or _("获取数据失败！"),
            data=None,
            params=extract.model_dump(),
        )

    @staticmethod
    def generate_mix_params(mix_id: str = None, detail_id: str = None):
        if mix_id:
            return True, mix_id
        return (False, detail_id) if detail_id else (None, None)

    @staticmethod
    def check_live_params(
        web_rid: str = None,
        room_id: str = None,
        sec_user_id: str = None,
    ) -> bool:
        return bool(web_rid or room_id and sec_user_id)

    async def handle_live(self, extract: Live | LiveTikTok, tiktok=False):
        if tiktok:
            data = await self.get_live_data_tiktok(
                extract.room_id,
                extract.cookie,
                extract.proxy,
            )
        else:
            data = await self.get_live_data(
                extract.web_rid,
                # extract.room_id,
                # extract.sec_user_id,
                cookie=extract.cookie,
                proxy=extract.proxy,
            )
        if extract.source:
            return [data]
        return await self.extractor.run(
            [data],
            None,
            "live",
            tiktok=tiktok,
        )
