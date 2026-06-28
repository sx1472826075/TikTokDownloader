WEB_INDEX_HTML = """
<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>DouK Downloader 管理台</title>
  <style>
    :root {
      color-scheme: light;
      --bg: #f5f7fb;
      --panel: #ffffff;
      --ink: #172033;
      --muted: #687386;
      --line: #dfe5ee;
      --accent: #146ef5;
      --accent-2: #12a87a;
      --danger: #c33a32;
      --shadow: 0 16px 45px rgba(24, 38, 63, .10);
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: Inter, "Segoe UI", "Microsoft YaHei", Arial, sans-serif;
      color: var(--ink);
      background: var(--bg);
    }
    header {
      padding: 24px clamp(16px, 4vw, 48px) 12px;
      background: #111827;
      color: #fff;
    }
    header h1 { margin: 0 0 6px; font-size: clamp(26px, 4vw, 42px); letter-spacing: 0; }
    header p { margin: 0; color: #cbd5e1; }
    main {
      width: min(1220px, calc(100% - 32px));
      margin: 22px auto 44px;
      display: grid;
      grid-template-columns: minmax(300px, 380px) 1fr;
      gap: 18px;
      align-items: start;
    }
    section, .card {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      box-shadow: var(--shadow);
    }
    section { padding: 18px; }
    h2 { margin: 0 0 14px; font-size: 18px; }
    label { display: grid; gap: 7px; margin: 12px 0; font-size: 13px; color: var(--muted); }
    input, textarea, select {
      width: 100%;
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 10px 11px;
      font: inherit;
      color: var(--ink);
      background: #fff;
      outline: none;
    }
    textarea { min-height: 92px; resize: vertical; }
    input:focus, textarea:focus, select:focus { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(20, 110, 245, .12); }
    .row { display: grid; grid-template-columns: 1fr 126px; gap: 10px; align-items: end; }
    .actions { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 12px; }
    button {
      border: 0;
      border-radius: 6px;
      padding: 10px 14px;
      font: inherit;
      font-weight: 650;
      cursor: pointer;
      color: #fff;
      background: var(--accent);
    }
    button.secondary { background: #344054; }
    button.success { background: var(--accent-2); }
    button:disabled { opacity: .55; cursor: wait; }
    .stack { display: grid; gap: 18px; }
    .status { min-height: 22px; margin-top: 12px; color: var(--muted); font-size: 13px; }
    .status.error { color: var(--danger); }
    .progress {
      display: none;
      margin-top: 12px;
      padding: 12px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: #f8fafc;
    }
    .progress.on { display: block; }
    .progress-track {
      width: 100%;
      height: 10px;
      overflow: hidden;
      border-radius: 999px;
      background: #dde5ef;
    }
    .progress-bar {
      width: 0%;
      height: 100%;
      background: var(--accent-2);
      transition: width .25s ease;
    }
    .progress-info {
      display: flex;
      justify-content: space-between;
      gap: 12px;
      margin-top: 8px;
      color: var(--muted);
      font-size: 13px;
    }
    .progress-current {
      margin-top: 6px;
      color: var(--muted);
      font-size: 12px;
      overflow-wrap: anywhere;
    }
    .video {
      display: grid;
      grid-template-columns: 210px 1fr;
      gap: 16px;
      padding: 14px;
      margin-top: 12px;
    }
    .video img, .result img {
      width: 100%;
      aspect-ratio: 16 / 9;
      object-fit: cover;
      border-radius: 6px;
      background: #eef2f7;
    }
    .meta { color: var(--muted); font-size: 13px; line-height: 1.7; }
    .title { margin: 0 0 8px; font-size: 18px; font-weight: 750; }
    .results { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 12px; margin-top: 12px; }
    .result { padding: 10px; }
    .result h3 { margin: 9px 0 6px; font-size: 14px; line-height: 1.45; }
    .result a { color: var(--accent); font-size: 13px; word-break: break-all; }
    .empty { padding: 24px; border: 1px dashed var(--line); border-radius: 8px; color: var(--muted); text-align: center; }
    @media (max-width: 860px) {
      main { grid-template-columns: 1fr; }
      .video { grid-template-columns: 1fr; }
      .row { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <header>
    <h1>DouK Downloader 管理台</h1>
    <p>配置 Cookie、解析抖音链接、按标题搜索 YouTube，并下载解析后的视频。</p>
  </header>
  <main>
    <section>
      <h2>服务配置</h2>
      <label>抖音 Cookie<textarea id="douyinCookie" spellcheck="false"></textarea></label>
      <label>YouTube Cookie<textarea id="youtubeCookie" spellcheck="false"></textarea></label>
      <label>下载根目录<input id="downloadRoot" placeholder="例如 D:\\Downloads" /></label>
      <label>下载子目录<input id="folderName" placeholder="Download" /></label>
      <div class="row">
        <label>YouTube 搜索数量
          <select id="youtubeCount">
            <option value="5">5</option>
            <option value="10">10</option>
          </select>
        </label>
        <button id="saveSettings">保存配置</button>
      </div>
      <div id="settingsStatus" class="status"></div>
    </section>
    <div class="stack">
      <section>
        <h2>抖音链接解析</h2>
        <label>抖音作品链接<textarea id="douyinLink" placeholder="粘贴抖音分享文案或作品链接"></textarea></label>
        <label>YouTube 搜索词<input id="youtubeKeyword" placeholder="解析后会自动填入抖音视频标题，可手动修改" /></label>
        <div class="actions">
          <button id="parseDouyin">解析</button>
          <button id="searchYoutube" class="secondary" disabled>YouTube 搜索</button>
          <button id="downloadDouyin" class="success" disabled>抖音视频下载</button>
        </div>
        <div id="douyinStatus" class="status"></div>
        <div id="downloadProgress" class="progress">
          <div class="progress-track"><div id="downloadBar" class="progress-bar"></div></div>
          <div class="progress-info">
            <span id="downloadStage">等待下载</span>
            <span id="downloadPercent">0%</span>
          </div>
          <div id="downloadCurrent" class="progress-current"></div>
        </div>
        <div id="douyinResult"></div>
      </section>
      <section>
        <h2>YouTube 搜索结果</h2>
        <div id="youtubeStatus" class="status"></div>
        <div id="youtubeResults" class="results"></div>
      </section>
    </div>
  </main>
  <script>
    const $ = (id) => document.getElementById(id);
    let parsedVideo = null;

    async function api(path, data, method = "POST") {
      const options = { method, headers: { "Content-Type": "application/json" } };
      if (data !== undefined) options.body = JSON.stringify(data);
      const response = await fetch(path, options);
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || body.message || "请求失败");
      return body;
    }

    function setBusy(button, busy) {
      button.disabled = busy;
      button.dataset.busy = busy ? "1" : "";
    }

    function showStatus(id, text, error = false) {
      const el = $(id);
      el.textContent = text || "";
      el.className = "status" + (error ? " error" : "");
    }

    function coverOf(video) {
      return video.cover || video.static_cover || video.dynamic_cover || "";
    }

    function renderVideo(video) {
      const cover = coverOf(video);
      $("douyinResult").innerHTML = `
        <div class="card video">
          <img src="${cover}" alt="视频封面" onerror="this.style.display='none'">
          <div>
            <p class="title">${video.title || video.desc || "未获取到标题"}</p>
            <div class="meta">
              <div>ID：${video.id || ""}</div>
              <div>类型：${video.type || ""}　时长：${video.duration || ""}</div>
              <div>作者：${video.nickname || ""}</div>
              <div>发布时间：${video.create_time || ""}</div>
              <div>点赞：${video.digg_count ?? "-"}　评论：${video.comment_count ?? "-"}　分享：${video.share_count ?? "-"}</div>
            </div>
          </div>
        </div>`;
    }

    function renderYoutube(items) {
      if (!items.length) {
        $("youtubeResults").innerHTML = `<div class="empty">没有搜索到可展示的视频</div>`;
        return;
      }
      $("youtubeResults").innerHTML = items.map((item) => `
        <div class="card result">
          <img src="${item.thumbnail || ""}" alt="YouTube 封面" onerror="this.style.display='none'">
          <h3>${item.title || "未知标题"}</h3>
          <a href="${item.url}" target="_blank" rel="noreferrer">${item.url}</a>
        </div>`).join("");
    }

    function formatBytes(value) {
      if (!value) return "0 B";
      const units = ["B", "KB", "MB", "GB"];
      let size = value;
      let unit = 0;
      while (size >= 1024 && unit < units.length - 1) {
        size = size / 1024;
        unit += 1;
      }
      return `${size.toFixed(unit ? 1 : 0)} ${units[unit]}`;
    }

    function renderDownloadProgress(job) {
      const box = $("downloadProgress");
      const percent = Number(job.percent || 0);
      box.classList.add("on");
      $("downloadBar").style.width = `${Math.max(0, Math.min(percent, 100))}%`;
      $("downloadPercent").textContent = job.total
        ? `${percent.toFixed(1)}% · ${formatBytes(job.completed)} / ${formatBytes(job.total)}`
        : (job.status === "running" ? "正在下载..." : `${percent.toFixed(1)}%`);
      $("downloadStage").textContent = job.stage || "下载中";
      $("downloadCurrent").textContent = job.current ? `当前文件：${job.current}` : (job.message || "");
    }

    async function pollDownload(jobId) {
      while (true) {
        const job = await api(`/web/downloads/${jobId}`, undefined, "GET");
        renderDownloadProgress(job);
        if (job.status === "completed") {
          showStatus("douyinStatus", job.message || "下载完成");
          $("downloadDouyin").disabled = false;
          return;
        }
        if (job.status === "failed") {
          showStatus("douyinStatus", job.message || "下载失败", true);
          $("downloadDouyin").disabled = false;
          return;
        }
        await new Promise((resolve) => setTimeout(resolve, 1000));
      }
    }

    async function loadSettings() {
      try {
        const data = await api("/web/settings", undefined, "GET");
        $("douyinCookie").value = data.cookie || "";
        $("youtubeCookie").value = data.youtube_cookie || "";
        $("downloadRoot").value = data.root || "";
        $("folderName").value = data.folder_name || "Download";
        $("youtubeCount").value = String(data.youtube_search_count || 5);
      } catch (error) {
        showStatus("settingsStatus", error.message, true);
      }
    }

    $("saveSettings").addEventListener("click", async () => {
      const button = $("saveSettings");
      setBusy(button, true);
      showStatus("settingsStatus", "正在保存...");
      try {
        await api("/web/settings", {
          cookie: $("douyinCookie").value.trim(),
          youtube_cookie: $("youtubeCookie").value.trim(),
          root: $("downloadRoot").value.trim(),
          folder_name: $("folderName").value.trim() || "Download",
          youtube_search_count: Number($("youtubeCount").value)
        });
        showStatus("settingsStatus", "配置已保存到 settings.json");
      } catch (error) {
        showStatus("settingsStatus", error.message, true);
      } finally {
        setBusy(button, false);
      }
    });

    $("parseDouyin").addEventListener("click", async () => {
      const button = $("parseDouyin");
      setBusy(button, true);
      parsedVideo = null;
      $("youtubeResults").innerHTML = "";
      $("douyinResult").innerHTML = "";
      $("youtubeKeyword").value = "";
      $("downloadProgress").classList.remove("on");
      $("searchYoutube").disabled = true;
      $("downloadDouyin").disabled = true;
      showStatus("douyinStatus", "正在解析抖音作品...");
      try {
        const data = await api("/web/douyin/parse", { text: $("douyinLink").value.trim() });
        parsedVideo = data;
        $("youtubeKeyword").value = data.title || data.desc || "";
        renderVideo(data);
        $("searchYoutube").disabled = false;
        $("downloadDouyin").disabled = false;
        showStatus("douyinStatus", "解析成功");
      } catch (error) {
        showStatus("douyinStatus", error.message, true);
      } finally {
        setBusy(button, false);
      }
    });

    $("searchYoutube").addEventListener("click", async () => {
      if (!parsedVideo) return;
      const keyword = $("youtubeKeyword").value.trim();
      if (!keyword) {
        showStatus("youtubeStatus", "请先填写 YouTube 搜索词", true);
        return;
      }
      const button = $("searchYoutube");
      setBusy(button, true);
      showStatus("youtubeStatus", "正在搜索 YouTube...");
      try {
        const data = await api("/web/youtube/search", {
          keyword,
          count: Number($("youtubeCount").value)
        });
        renderYoutube(data.results || []);
        showStatus("youtubeStatus", `找到 ${(data.results || []).length} 个结果`);
      } catch (error) {
        showStatus("youtubeStatus", error.message, true);
      } finally {
        button.disabled = false;
      }
    });

    $("downloadDouyin").addEventListener("click", async () => {
      if (!parsedVideo) return;
      const button = $("downloadDouyin");
      setBusy(button, true);
      showStatus("douyinStatus", "正在创建下载任务...");
      $("downloadProgress").classList.add("on");
      $("downloadBar").style.width = "0%";
      $("downloadStage").textContent = "等待下载";
      $("downloadPercent").textContent = "0%";
      $("downloadCurrent").textContent = "";
      try {
        const data = await api("/web/douyin/download", { detail_id: parsedVideo.id });
        renderDownloadProgress(data);
        showStatus("douyinStatus", data.message || "下载任务已创建");
        await pollDownload(data.job_id);
      } catch (error) {
        showStatus("douyinStatus", error.message, true);
      } finally {
        setBusy(button, false);
      }
    });

    loadSettings();
  </script>
</body>
</html>
"""
