// 试卷转 Markdown 前端逻辑：上传 → 分段轮询进度 → 渲染预览 → 下载。
// 仅以 status==="succeeded" 判定成功，绝不凭 percent 推断（设计要求）。
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const els = {
    file: $("file"), dropzone: $("dropzone"), hint: $("hint"), submit: $("submit"),
    uploader: $("uploader"), progress: $("progress"), result: $("result"),
    stage: $("stage"), percent: $("percent"), bar: $("bar"), cancel: $("cancel"),
    preview: $("preview"), download: $("download"), toast: $("toast"),
    grade: $("grade"), grading: $("grading"),
    settingsToggle: $("settings-toggle"), settings: $("settings"),
    llmBaseUrl: $("llm-base-url"), llmApiKey: $("llm-api-key"), llmModel: $("llm-model"),
    fetchModels: $("fetch-models"), modelList: $("model-list"),
  };

  const STAGE_TEXT = {
    queued: "排队中", model_loading: "加载模型", layout: "版面分析", ocr: "文字识别",
    table: "表格解析", formula: "公式解析", markdown: "生成 Markdown", done: "完成",
  };

  const ACCEPT = ["jpg", "jpeg", "png"];

  // markdown-it + KaTeX(texmath) + 图片地址改写（assets/ → /api/tasks/{id}/assets/）。
  const md = window.markdownit({ html: true, linkify: true });
  md.use(window.texmath, { engine: window.katex, delimiters: "dollars", katexOptions: { throwOnError: false } });
  const baseImage = md.renderer.rules.image;
  md.renderer.rules.image = (tokens, idx, options, env, self) => {
    const token = tokens[idx];
    const i = token.attrIndex("src");
    if (i >= 0 && env && env.taskId && /^assets\//.test(token.attrs[i][1])) {
      token.attrs[i][1] = `/api/tasks/${env.taskId}/${token.attrs[i][1]}`;
    }
    return baseImage ? baseImage(tokens, idx, options, env, self) : self.renderToken(tokens, idx, options);
  };

  let selected = null;
  let polling = false;
  let pollTimer = null;
  let currentTaskId = null;

  function toast(message) {
    els.toast.textContent = message;
    els.toast.classList.toggle("hidden", !message);
  }

  function show(section) {
    els.uploader.classList.toggle("hidden", section !== "uploader");
    els.progress.classList.toggle("hidden", section !== "progress");
    els.result.classList.toggle("hidden", section !== "result");
  }

  function pickFile(file) {
    if (!file) return;
    const ext = (file.name.split(".").pop() || "").toLowerCase();
    if (!ACCEPT.includes(ext)) {
      toast("仅支持 JPG / PNG 文件");
      return;
    }
    toast("");
    selected = file;
    els.hint.textContent = file.name;
    els.submit.disabled = false;
  }

  els.file.addEventListener("change", (e) => pickFile(e.target.files[0]));

  ["dragover", "dragenter"].forEach((evt) =>
    els.dropzone.addEventListener(evt, (e) => { e.preventDefault(); els.dropzone.classList.add("dragover"); }));
  ["dragleave", "drop"].forEach((evt) =>
    els.dropzone.addEventListener(evt, () => els.dropzone.classList.remove("dragover")));
  els.dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    if (e.dataTransfer.files.length) pickFile(e.dataTransfer.files[0]);
  });

  els.submit.addEventListener("click", submit);
  els.cancel.addEventListener("click", reset);
  els.grade.addEventListener("click", () => grade(currentTaskId));

  async function submit() {
    if (!selected) return;
    els.submit.disabled = true;
    const body = new FormData();
    body.append("file", selected);
    let resp;
    try {
      resp = await fetch("/api/tasks", { method: "POST", body });
    } catch {
      toast("网络错误，请重试");
      els.submit.disabled = false;
      return;
    }
    const data = await resp.json().catch(() => ({}));
    if (resp.status !== 202) {
      toast((data.error && data.error.message) || "提交失败");
      els.submit.disabled = false;
      return;
    }
    toast("");
    setProgress("queued", 0);
    show("progress");
    poll(data.task_id, Date.now());
  }

  function bandInterval(startedAt) {
    if (document.hidden) return 3000;
    if (Date.now() - startedAt > 30000) return 1500;
    return 800;
  }

  function poll(taskId, startedAt) {
    polling = true;
    const tick = async () => {
      if (!polling) return;
      let task;
      try {
        task = await (await fetch(`/api/tasks/${taskId}`)).json();
      } catch {
        pollTimer = setTimeout(tick, 1500);
        return;
      }
      setProgress(task.progress.stage, task.progress.percent);
      if (task.status === "succeeded") { polling = false; finish(taskId); return; }
      if (task.status === "failed") {
        polling = false;
        toast((task.error && `处理失败：${task.error}`) || "处理失败");
        reset();
        return;
      }
      pollTimer = setTimeout(tick, bandInterval(startedAt));
    };
    tick();
  }

  function setProgress(stage, percent) {
    els.stage.textContent = STAGE_TEXT[stage] || stage;
    els.percent.textContent = `${percent}%`;
    els.bar.style.width = `${percent}%`;
  }

  async function finish(taskId) {
    let result;
    try {
      result = await (await fetch(`/api/tasks/${taskId}/result`)).json();
    } catch {
      toast("获取结果失败");
      reset();
      return;
    }
    const html = md.render(result.markdown || "", { taskId });
    els.preview.innerHTML = window.DOMPurify.sanitize(html);
    els.download.href = `/api/tasks/${taskId}/download`;
    currentTaskId = taskId;
    els.grading.innerHTML = "";
    els.grading.classList.add("hidden");
    els.grade.disabled = false;
    els.grade.textContent = "AI 批改";
    show("result");
  }

  // 点击批改：POST SSE，按空行切分事件，累加 delta 并实时渲染（[DONE] 收尾）。
  async function grade(taskId) {
    if (!taskId) return;
    els.grade.disabled = true;
    els.grade.textContent = "批改中…";
    els.grading.classList.remove("hidden");
    els.grading.innerHTML = "";
    let buffer = "";
    try {
      const resp = await fetch(`/api/tasks/${taskId}/grade`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(llmConfig()),
      });
      if (!resp.ok) {
        const e = await resp.json().catch(() => ({}));
        throw new Error((e.error && e.error.message) || "批改失败");
      }
      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let sse = "";
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        sse += decoder.decode(value, { stream: true });
        const parts = sse.split("\n\n");
        sse = parts.pop();
        for (const part of parts) {
          const t = part.trim();
          if (!t.startsWith("data:")) continue;
          const data = t.slice(5).trim();
          if (data === "[DONE]") continue;
          let obj;
          try { obj = JSON.parse(data); } catch { continue; }
          if (obj.error) { toast(obj.error); continue; }
          if (obj.delta) {
            buffer += obj.delta;
            els.grading.innerHTML = window.DOMPurify.sanitize(md.render(buffer, { taskId }));
          }
        }
      }
    } catch (err) {
      toast(err.message || "批改失败");
    } finally {
      els.grade.disabled = false;
      els.grade.textContent = "AI 批改";
    }
  }

  function reset() {
    polling = false;
    if (pollTimer) clearTimeout(pollTimer);
    selected = null;
    els.file.value = "";
    els.hint.textContent = "支持 JPG / PNG";
    els.submit.disabled = true;
    currentTaskId = null;
    els.grading.innerHTML = "";
    els.grading.classList.add("hidden");
    els.grade.textContent = "AI 批改";
    show("uploader");
  }

  // LLM 配置经 localStorage 持久化（BYOK）；随批改请求发送，后端空值回退环境变量。
  const LLM_KEY = "exam_md_llm";

  function loadLlm() {
    let saved = {};
    try { saved = JSON.parse(localStorage.getItem(LLM_KEY) || "{}"); } catch { saved = {}; }
    els.llmBaseUrl.value = saved.base_url || "";
    els.llmApiKey.value = saved.api_key || "";
    els.llmModel.value = saved.model || "";
  }

  function llmConfig() {
    return {
      base_url: els.llmBaseUrl.value.trim(),
      api_key: els.llmApiKey.value.trim(),
      model: els.llmModel.value.trim(),
    };
  }

  function saveLlm() {
    localStorage.setItem(LLM_KEY, JSON.stringify(llmConfig()));
  }

  // 获取模型：经后端代理 OpenAI 兼容 /models，填充 datalist 供下拉选择（仍可手填）。
  async function fetchModels() {
    const { base_url, api_key } = llmConfig();
    if (!base_url) { toast("请先填写 API 地址"); return; }
    els.fetchModels.disabled = true;
    els.fetchModels.textContent = "获取中…";
    try {
      const resp = await fetch("/api/llm/models", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ base_url, api_key }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error((data.error && data.error.message) || "获取模型失败");
      els.modelList.innerHTML = "";
      (data.models || []).forEach((id) => {
        const opt = document.createElement("option");
        opt.value = id;
        els.modelList.appendChild(opt);
      });
      toast((data.models || []).length ? "" : "未获取到模型");
    } catch (err) {
      toast(err.message || "获取模型失败");
    } finally {
      els.fetchModels.disabled = false;
      els.fetchModels.textContent = "获取";
    }
  }

  els.settingsToggle.addEventListener("click", () => els.settings.classList.toggle("hidden"));
  els.fetchModels.addEventListener("click", fetchModels);
  [els.llmBaseUrl, els.llmApiKey, els.llmModel].forEach((el) => el.addEventListener("input", saveLlm));
  loadLlm();
})();
