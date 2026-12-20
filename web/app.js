"use strict";
const $ = (s) => document.querySelector(s),
  $$ = (s) => [...document.querySelectorAll(s)];
const labels = {
  event: "日常经历",
  fact: "关键事实",
  preference: "偏好习惯",
  commitment: "约定任务",
  relationship: "人物关系",
  profile: "人物画像",
  resource: "资源线索",
  self: "自我认知",
  common: "常识/世界",
};
const fields = {
  compress_input_chars: "每批压缩输入预算（字符）",
  auto_migrate: "自动安全迁移旧记忆",
  mutual_exclusion: "迁移成功后互斥旧插件",
  migration_max_chars: "旧记忆迁移字符上限",
  migration_decay_half_life_days: "导入时的记忆年龄折算（天）",
  enabled: "启用记忆系统",
  bootstrap_seed: "旧历史播种",
  inject_recent_raw: "注入最近原文",
  capture_enabled: "记录对话与感知",
  auto_inject: "持续上下文注入",
  fact_view: "事实视图",
  expand_query: "窄查询自动扩词召回",
  compress_persona: "压缩带人设",
  audit_persona: "审计带人设",
  inject_mode: "注入形态",
  proactive_jitter: "主动感知随机偏移（秒）",
  proactive_min_sessions: "每轮最少会话数",
  proactive_max_sessions: "每轮最多会话数",
  proactive_rotate: "轮流挑选会话",
  memorize_cover_check: "保存永久记忆前先查事实覆盖",
  permanent_tidy_enabled: "永久记忆定期整理",
  permanent_tidy_on_write: "记住后立即整理",
  permanent_cap: "永久记忆条数上限",
  permanent_budget_chars: "永久记忆字符预算",
  permanent_tidy_batch: "每次整理条数",
  permanent_tidy_days: "同一条整理间隔（天）",
  permanent_overcap_extract_lowest: "超限自动提取最低条",
  permanent_overcap_extract_max: "单次自动提取上限",
  permanent_tidy_retry_minutes: "维护失败重试间隔（分钟）",
  fact_merge_cross_threshold: "跨类别重复阈值",
  fact_merge_evidence: "去重判定附原文证据",
  rotate_enabled: "轮换召回槽位（总开关）",
  rotate_count: "轮换槽位条数（事实槽）",
  rotate_keep_rounds: "轮换保留轮数",
  rotate_min_hits: "轮换命中阈值",
  rotate_cooldown_rounds: "轮换冷却轮数",
  rotate_archive_enabled: "档案槽独立开关（不关事实槽）",
  rotate_archive_chars: "档案槽每批正文字数上限",
  rotate_archive_count: "档案槽每批条数",
  cold_archive_enabled: "冷归档",
  cold_archive_days: "冷归档天数",
  cold_archive_path: "冷归档库文件路径",
  cold_archive_auto: "冷归档自动执行",
  inject_budget_ms: "每轮注入时间预算（毫秒）",
  common_field_mode: "场域常识跨会话",
  common_compensate_enabled: "常识分块后补回普通事实",
  common_compensate_ratio: "常识补回比例",
  common_compensate_max: "常识补回上限（条）",
  permanent_dedupe_cross_threshold: "永久记忆跨会话去重阈值",
  fact_recall_min_score: "事实内容匹配门槛",
  recall_skip_media: "召回跳过表情/图片-only 消息",
  compress_input_max_chars: "每批压缩的原文上限（字符）",
  compress_stale_after_days: "陈旧记忆几天后开始消化",
  fact_sink_threshold: "常驻下沉阈值",
  compress_idle_after_hours: "会话闲置几小时后收尾",
  compress_idle_cooldown_min: "收尾压缩的冷却（分钟）",
  compress_batches_per_job: "单个压缩任务最多连压几批",
  compress_batch_mode: "压缩分批方式",
  compress_rounds: "每批压缩轮数",
  threshold: "首层压缩阈值",
  batch_size: "首层每批条数",
  probability: "自动压缩概率",
  max_level: "最大压缩层级",
  compress_model: "压缩与合并模型",
  audit_model: "审计模型",
  embedding_model: "可选向量模型（启用后可能计费）",
  semantic_enabled: "启用向量检索（默认关闭）",
  audit_enabled: "后台审计",
  audit_interval: "审计间隔（秒）",
  audit_batch: "每批审计事实数",
  audit_recheck_days: "审计冷却（天）",
  audit_daily_calls: "审计每日调用上限",
  model_timeout: "模型超时（秒）",
  model_retries: "模型失败重试次数",
  worker_count: "后台并发数",
  context_chars: "上下文字符预算",
  token_warning: "估算 Token 警告线",
  recall_keywords: "回忆提示词",
  recall_scope: "Bot可访问范围",
  top_k: "感知事实批量（×10）",
  proactive_enabled: "定时主动感知",
  proactive_interval: "主动感知间隔（秒）",
  proactive_sessions: "主动感知会话",
  compress_instruction: "压缩补充要求",
  ooc_filter_enabled: "安全对齐失态过滤",
  ooc_filter_prompt: "失态过滤提示词",
  fact_merge_enabled: "写入时自动合并事实",
  fact_merge_threshold: "事实合并触发阈值",
  fact_merge_soft_chars: "事实合并字数（提示词）",
  fact_merge_max_chars: "事实合并字数（硬上限）",
  fact_merge_soft_reason_chars: "事实合并理由（提示词）",
  fact_merge_reason_chars: "事实合并理由（硬上限）",
  fact_merge_batch_clusters: "事实合并每批簇数",
  fact_merge_prompt: "事实合并提示词",
  cross_session_merge: "跨会话合并（身份类）",
  merge_pending_hide: "合并前不参与检索",
  boot_enabled: "打开面板时播放载入动画",
  boot_replay_seconds: "载入动画重播冷却（秒）",
  session_affinity: "全局召回优先当前会话",
  permanent_dedupe: "自动合并相似永久记忆",
  dedupe_force_merge: "检测到相似就强制合并",
  dedupe_threshold: "永久记忆相似度阈值",
  record_merge_soft_chars: "永久记忆合并字数（提示词）",
  record_merge_max_chars: "永久记忆合并字数（硬上限）",
  record_merge_soft_reason_chars: "永久记忆合并理由（提示词）",
  record_merge_reason_chars: "永久记忆合并理由（硬上限）",
  record_merge_prompt: "永久记忆合并提示词",
  profile_summary_count: "画像摘要条数",
  profile_neighbors: "相关人物召回",
  profile_neighbors_max: "相关人物最多几个",
  search_active_only: "检索默认只搜常驻",
  cold_after_days: "归档转入冷归档天数",
  tidy_rebuild_bot_enabled: "允许 Bot 强制重提取单条事实",
  tidy_rebuild_bot_cooldown_minutes: "Bot 强制重提取的间隔（分钟）",
};
let ctx = null,
  tab = "home",
  status = null,
  asset = "",
  config = null,
  configDirty = false,
  offset = 0,
  total = 0,
  factOffset = 0,
  current = null,
  autoRefresh = localStorage.getItem("alife-auto-refresh") !== "off",
  refreshTimer = null,
  models = [];
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const date = (t) =>
  new Date(t * 1000).toLocaleString("zh-CN", { hour12: false });
function toast(t) {
  $("#toast").textContent = t;
  $("#toast").classList.remove("hide");
  setTimeout(() => $("#toast").classList.add("hide"), 3500);
}
function fail(e) {
  const dialog = $("dialog[open]");
  if (dialog) {
    let box = dialog.querySelector(".dialog-error");
    if (!box) {
      box = document.createElement("p");
      box.className = "dialog-error";
      box.setAttribute("role", "alert");
      dialog.prepend(box);
    }
    box.textContent = e.message;
  }
  toast(e.message);
  $("#error").textContent = e.message;
  $("#error").classList.remove("hide");
}
async function api(path, body) {
  const token = window.PluginPageContext?.getToken?.();
  const r = await fetch(
    "/api/plugin/" +
      encodeURIComponent(ctx?.pluginId || "alife_memory_z") +
      path,
    {
      method: body === undefined ? "GET" : "POST",
      credentials: "same-origin",
      cache: "no-store",
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: "Bearer " + token } : {}),
      },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    },
  );
  if (!r.ok) {
    if (r.status === 409) {
      // v2.18.12：文案把"发生了什么 / 你的输入还在 / 两条出路"讲清楚 ✓
      // （旧文案说"重新打开最新版本后再保存" ✗ 照做仍会冲突 ✗ → 是错误指引 ✓）
      const err = Error(
        // ★ 2026-09-27：这条 409 是**通用**的（设置/记忆都会走到这里）
        //   旧文案一开口就说"设置"✗ ⇒ 编辑记忆的人看到会懵 ✓ ⇒ 改成中性表述 ✓
        "这条内容已在别处被改过（另一个页面保存过，或后台整理/插件重载更新过）。" +
          "你这边有未保存的修改，为避免覆盖那边的改动，我没有直接保存 —— 你的输入没有丢。",
      );
      err.status = 409;
      throw err;
    }
    const detail = await r.json().catch(() => ({}));
    // ★ 2026-12-09（用户实测）：旧文案对所有 422 都说"检查关系是否表达具体含义"
    //   ⇒ 实际原因是别的字段时完全误导 ✗。现在后端会回**字段级中文原因**
    //   （例如"实体：不能为空"/"关系第 1 条：谓词没有表达具体关系"），原样展示 ✓
    const reason =
      typeof detail.detail === "string" && detail.detail.trim()
        ? detail.detail.trim()
        : "";
    throw Error(
      r.status === 422
        ? "输入不符合要求：" +
            (reason || "请检查必填项、长度和取值范围。")
        : r.status === 409
          ? "配置已在别处被改动 ⇒ 请刷新页面后重试（本次未保存）"
          : "操作失败（" + r.status + "），请检查连接或登录状态。",
    );
  }
  return r.json();
}
function empty(t) {
  return (
    '<div class="empty">◇<strong>' +
    esc(t) +
    "</strong>开始对话，或添加一段珍贵的永久记忆。</div>"
  );
}
function saveDraft() {
  try {
    sessionStorage.setItem(
      "alife-draft",
      JSON.stringify({
        tab,
        configDirty,
        config: configDirty ? readConfig() : null,
        configRevision: config?.revision,
        nameDraft: $("#nameEditor").open
          ? {
              row: selectedName,
              name: $("#nameValue").value,
              reason: $("#nameReason").value,
            }
          : null,
        editor: $("#editor").open
          ? {
              current,
              text: $("#editText").value,
              factPatch: factPatch(),
              newSid: $("#newSid")?.value,
            }
          : null,
      }),
    );
  } catch {}
}
function factPatch() {
  const out = {};
  $$("#factFields [data-field]").forEach((e) => {
    // ★ 2026-10-10：importance 必须是**数字** ✓（/edit 的 patch 期望 int ✗ 传字符串会 422 ✓）
    out[e.dataset.field] =
      e.dataset.field === "importance" ? Number(e.value) : e.value;
  });
  return out;
}
function renderMigration(m) {
  if (!m) return;
  const names = {
    kira_plugin_simple_memory: "默认记忆",
    kira_plugin_kiraos: "KiraOS",
    kira_plugin_hippocampus_memory: "海马体记忆",
  };
  const reasons = {
    too_long: "超过字符上限",
    empty: "空内容",
    placeholder: "占位内容",
    invalid_text: "文本类型错误",
    invalid_fields: "字段不规范",
    markup_or_serialized_output: "代码/标记/序列化输出",
    control_characters: "控制字符",
    repetition: "重复乱码",
  };
  $("#migrationReport").innerHTML =
    "<p>" +
    esc(
      m.conflicts?.length
        ? "检测到已启用的旧插件；互斥开启时 Alife 暂停，避免争抢记忆。"
        : m.note || "自动迁移未运行",
    ) +
    "</p><p>累计接续 <strong>" +
    m.total_imported +
    "</strong> 条唯一记忆</p>" +
    m.reports
      .map(
        (r) =>
          '<div class="task"><strong>' +
          esc(names[r.source] || r.source) +
          "</strong><span>本次新增 " +
          r.imported +
          " · 已处理 " +
          r.duplicate +
          " · 跳过 " +
          r.skipped +
          " · 待确认归属 " +
          r.unscoped +
          " · 读取错误 " +
          r.errors.length +
          "</span></div>" +
          r.errors
            .map(
              (e) =>
                '<p class="danger">' +
                esc(e.file) +
                " · " +
                esc(e.reason) +
                (e.detail ? " · " + esc(e.detail) : "") +
                "</p>",
            )
            .join(""),
      )
      .join("") +
    m.skips
      .map(
        (r) =>
          "<small>" +
          esc(names[r.source] || r.source) +
          "：" +
          esc(reasons[r.reason] || r.reason) +
          " " +
          r.count +
          " 条</small><br>",
      )
      .join("");
}
// ★ 2026-10-10（③）：**可手动「立即重试」**的任务种类 ✓
//   必须与后端 `contracts.Job.kind` 的 Literal 一致 ✓（不一致会 422 ✗）
//   其余（classify / proactive）由调度自动重来 ⇒ 不给按钮 ✓
const JOB_RETRY_KINDS = ["compress", "audit", "reindex", "dedupe", "tidy", "rewrite", "fact_merge"];

function tasksHtml(jobs) {
  return jobs.length
    ? jobs
        .map(
          (j) =>
            '<div class="task"><div><strong>' +
            esc(JOB_KINDS[j.kind] || j.kind) +
            '</strong><div class="muted">' +
            esc(j.sid) +
            "</div><small>" +
            esc(
              j.detail === "TimeoutError"
                ? "旧任务超时：可减小批次、提高超时或更换模型后重新排队。"
                : humanDetail(j.detail) || date(j.created),
            ) +
            '</small></div><div class="actions">' +
            (j.state === "failed" && JOB_RETRY_KINDS.includes(j.kind)
              ? '<button data-jobretry="' + esc(j.id) + '" data-kind="' +
                esc(j.kind) + '" data-sid="' + esc(j.sid) +
                '" title="立即重试（安全）：任务体按**当前内容**重新规划 ⇒ 不会重放旧快照 ✗；同类任务已在队列/执行中则复用同一行 ⇒ 不会重复 ✓">立即重试</button>'
              : "") +
            '<button data-jobdetail="' +
            esc(j.id) +
            '">明细</button></div><span class="state-' +
            esc(j.state) +
            '">' +
            esc(
              {
                queued: "排队中",
                running: "处理中",
                completed: "已完成",
                failed: "失败",
              }[j.state] || j.state,
            ) +
            "</span></div>",
        )
        .join("")
    : empty("暂时没有后台任务");
}
const JOB_KINDS = {
  compress: "分层压缩",
  audit: "事实审计",
  reindex: "语义索引",
  classify: "记忆归类",
  dedupe: "永久记忆合并",
  rewrite: "重整理事实",
  fact_merge: "事实合并",
  tidy: "永久记忆整理",
  proactive: "主动感知",
};
const JOB_ACTIONS = {
  archive: "记忆存档",
  compressed: "已并入存档",
  merged: "并入",
  rewrite: "重做合并",
  keep: "保留",
  correct: "修正",
  merge: "合并",
  retract: "撤回",
  retract_failed: "未撤回",
  classify: "分类",
  keep: "保留",
  extract: "提炼成事实",
  split: "拆分保留",
};
function bindJobButtons() {
  // 注意：只绑明细按钮。手动排队按钮用的是 data-job，混用会把它们的点击覆盖掉。
  // 属性名必须与模板写出的 data-jobdetail 一致（曾写成 dataset.job → 请求 /job/undefined → 404）。
  $$("[data-jobdetail]").forEach(
    (b) => (b.onclick = (e) => {
      e.stopPropagation();
      guard(() => openJob(b.dataset.jobdetail));
    }),
  );
  // ★ 2026-10-10（③）：失败任务的「立即重试」—— 走既有 POST /jobs ✓
  //   安全性（用户关心的三点）：
  //     ① 同 (kind,sid) 在 jobs 表只有一行 ⇒ 排队中复用 / 完结才重开 ⇒ **不会重复** ✓
  //     ② 任务体（如压缩）**重读当前内容**再规划 ⇒ 新内容不会被旧结果覆盖 ✓
  //     ③ 手动排队标 automatic=0 ⇒ 明细里能看出是人工点的 ✓
  $$("[data-jobretry]").forEach((b) =>
    (b.onclick = (e) => {
      e.stopPropagation();
      b.disabled = true;
      const jid = String(b.dataset.jobretry || "").slice(0, 8);
      guard(async () => {
        await api("/jobs", { kind: b.dataset.kind, sid: b.dataset.sid });
        toast("任务 " + jid + " 已排队：将按当前内容重新处理 ✓（同类任务进行中则并入同一条 ✓）");
      });
    }),
  );
}
// 任务的 detail 有两种形态：**运行中/排队中**是参数 JSON（force/ids ✓），
// **跑完后**是人话结论 ✓。直接显示原始 JSON 对用户没意义 ✗
// （2026-09-18 用户反馈：排队中的「永久记忆整理」卡片显示 {"force": true, "ids": []} ✓）
function humanDetail(detail) {
  if (!detail) return "";
  if (detail[0] !== "{") return detail;      // 已经是人话 ✓ 原样用 ✓
  try {
    const d = JSON.parse(detail);
    const bits = [];
    if (d.force) bits.push("无视冷却");
    if (Array.isArray(d.ids) && d.ids.length) bits.push("指定 " + d.ids.length + " 条");
    if (d.reason) bits.push(String(d.reason));
    return bits.length ? bits.join(" · ") + " · 排队中" : "排队中";
  } catch (e) {
    return detail;      // 解析不了就原样显示 ✓（宁可难看，也别把信息吞掉 ✓）
  }
}

async function openJob(id) {
  if (!id) {
    // 防御：属性名写错时曾经发出 GET /job/undefined 这种请求，只会换来一个 404
    toast("这条任务没有可查看的明细");
    return;
  }
  const data = await api("/job/" + encodeURIComponent(id));
  const names = data.names || {};
  const label = (value) => (names[value] ? names[value] + " · " + value : value);
  const job = data.job;
  $("#jobTitle").textContent = "任务明细 · " + (JOB_KINDS[job.kind] || job.kind);
  $("#jobMeta").textContent =
    [job.sid, humanDetail(job.detail), date(job.created)].filter(Boolean).join(" · ");
  const byTarget = {};
  data.items.forEach((item) => {
    if (item.fact) byTarget[item.fact.id] = item.fact.content;
    else if (item.record) byTarget[item.record.id] = item.record.summary;
  });
  $("#jobItems").innerHTML = data.items.length
    ? data.items
        .map((item, i) => {
          const target = item.record || item.fact;
          const text = item.record
            ? item.record.summary
            : item.fact
              ? item.fact.content
              : "（已不可读取）";
          // 修正 / 并入：把「改前 → 改后」直接摆出来
          const shifted =
            item.action === "merged"
              ? [item.before, byTarget[item.note] || item.note]
              : item.action === "rewrite" && item.before
                ? [item.before, text]
                : item.action === "correct" && item.before && item.before !== text
                  ? [item.before, text]
                  : item.action === "extract" && item.kind === "record" && item.before
                    ? [item.before, "已提炼为事实（原条移出常驻）"]
                    : item.action === "archive" && item.kind === "record" && item.before
                      ? [item.before, "已归档（移出常驻）"]
                      : null;
          const arrow = shifted
            ? '<div class="arrow"><span class="from">' +
              esc(shifted[0]) +
              '</span><i>→</i><strong>' +
              esc(shifted[1]) +
              "</strong></div>"
            : "<strong>" + esc(text || "（空）") + "</strong>";
          const meta = item.record
            ? [
                item.record.permanent ? "永久记忆" : "L" + item.record.level,
                date(item.record.start) + " — " + date(item.record.end),
                label(item.record.sid),
                item.record.users.map(label).join(" · "),
              ]
                .filter(Boolean)
                .join(" · ")
            : item.fact
              ? [
                  label(item.fact.subject),
                  labels[item.fact.category] || item.fact.category,
                  "重要度 " + item.fact.importance,
                ].join(" · ")
              : "";
          return (
            '<div class="task"><div><span class="tag">' +
            esc(JOB_ACTIONS[item.action] || item.action) +
            (item.fact &&
            item.fact.deleted &&
            item.action !== "merged" &&
            item.action !== "rewrite"
              ? '<span class="tag off">已撤回</span>'
              : "") +
            "</span> " +
            arrow +
            '<div class="muted">' +
            esc(meta) +
            (item.note && item.kind === "fact" && item.action !== "merged"
              ? "<br>依据：" + esc(item.note)
              : "") +
            "</div></div>" +
            (target
              ? '<button data-jobitem="' + i + '">查看与编辑</button>'
              : "") +
            "</div>"
          );
        })
        .join("")
    : empty("这次任务没有留下明细");
  $$("[data-jobitem]").forEach(
    (b) =>
      (b.onclick = () =>
        guard(() => {
          const item = data.items[Number(b.dataset.jobitem)];
          $("#jobDialog").close();
          if (item.kind === "fact" && item.fact) return openFact({ id: item.fact.id });
          if (item.record) return openRecord(item.record.id);
        })),
  );
  $("#jobDialog").showModal();
}
$("#closeJob").onclick = () => $("#jobDialog").close();

/* v2.18.7：容量 / 召回用量的标签**写在 index.html 里**（#capTag / #recallTag）✓
   不再运行时 createElement 插入 ✗ —— 那种做法一旦那块 DOM 重渲染就丢 ✓ */

async function poll() {
  try {
    const next = await api("/status");
    // v2.18.7：L0 容量 / 召回用量 —— 元素**写在 index.html 里** ✓ 这里只更新文字 ✓
    // 原来用 createElement 插到 #searchIndex 旁 ✗ 是运行时插入 ✓ 一旦该区域被重渲染就丢 ✓
    // 更关键：capacity_stats 拿连接的方式在本项目里不存在 ✗ → 恒返回 {} → 永远「L0 容量 —」✓
    const cap = next.capacity || {};
    const levels = cap.levels || {};
    const years = cap.years || {};
    const total = Object.values(levels).reduce((sum, n) => sum + (n || 0), 0);
    const capParts = [];
    if (cap.db_bytes) capParts.push("库 " + (cap.db_bytes / 1048576).toFixed(1) + " MB");
    if (total) capParts.push("记录 " + total);
    if (cap.fts_rows) capParts.push("索引 " + cap.fts_rows);
    const ys = Object.keys(years).sort().slice(-2);
    if (ys.length) capParts.push(ys.map((y) => y.slice(2) + "年 " + years[y]).join(" · "));
    const capEl = $("#capTag");
    if (capEl) capEl.textContent = capParts.length ? "L0 " + capParts.join(" | ") : "L0 容量 —";
    const u = next.recall_usage || {};
    const recallEl = $("#recallTag");
    if (recallEl) {
      recallEl.textContent = u.total_calls
        ? "召回 " + u.total_calls + " 次 | " + ((u.total_chars || 0) / 1024).toFixed(1) + "k 字符"
        : "召回 —";
    }
    const conn = next.enabled
      ? autoRefresh
        ? "已连接 · 实时同步"
        : "已连接 · 手动同步"
      : "已连接 · 已暂停";
    // 带上版本与资源指纹：一眼能看出前端是不是旧版
    // （旧版页面缺新功能时，先看这里对不对得上插件版本）
    if (next.search_index) {
      const labels = {
        ready: "索引 已启用",
        building: "索引 回填中",
        unavailable: "索引 不可用（全表检索）",
      };
      const badge = $("#searchIndex");
      if (badge) badge.textContent = labels[next.search_index] || "索引 —";
    }
    // ★ 2026-09-29：JEV 状态小灯（就绪 / 熔断中剩余秒 / 未就绪原因 ✓）
    //   后端 /status 的 jev 字段是**只读快照** ✓ 这里只渲染 ✗ 不触发任何调用 ✓
    const jv = next.jev || {};
    const jevEl = $("#jevTag");
    if (jevEl) {
      if (!jv.enabled) {
        jevEl.classList.add("hide");
      } else {
        jevEl.classList.remove("hide");
        const cd = Number(jv.cooldown_left || 0);
        if (jv.ready) {
          jevEl.textContent = "JEV 就绪" + (jv.model ? " | " + jv.model : "");
        } else if (cd > 0) {
          jevEl.textContent = "JEV 熔断中 | 剩余 " + cd + "s";
        } else {
          jevEl.textContent = "JEV 未就绪";
        }
        jevEl.title = [
          jv.why || "",
          jv.last_error ? "上次失败：" + jv.last_error : "",
          "就绪=可用 ✓ 熔断中=连续失败被冷却（期间一律走原逻辑 ✓）",
        ].filter(Boolean).join(" ｜ ");
      }
    }
    $("#connection").textContent = next.version
      ? conn + " · v" + next.version
      : conn;
    if (asset && asset !== next.assets) {
      // 插件文件变了：带版本参数跳转，绕开 WebView 的静态缓存
      // （普通 reload() 会把缓存的 index.html/app.js 再拿一遍，于是"看不到新按钮"）
      saveDraft();
      const url = location.pathname + "?v=" + encodeURIComponent(next.assets);
      location.replace(url);
      return;
    }
    asset = next.assets;
    const changed = !status || next.revision !== status.revision;
    status = next;
    if (next.boot) {
      bootConfig = {
        enabled: next.boot.enabled !== false,
        replay_seconds: Number(next.boot.replay_seconds) || 0,
      };
      localStorage.setItem("alife-boot", JSON.stringify(bootConfig));
      if (!bootConfig.enabled && bootPlaying) endBoot();
    }
    renderMigration(next.migration);
    renderBootstrapNotice(next.bootstrap_review);
    $$('[data-job="reindex"]').forEach((e) => {
      e.disabled = !next.semantic_enabled;
      e.title = next.semantic_enabled
        ? "将调用所选向量模型，可能计费"
        : "向量检索默认关闭；本地检索仍可使用";
    });
    $("#stats").innerHTML = [
      ["所有存档", next.records, "含完整原始记录"],
      ["归类事实", next.facts, "每条均有来源"],
      ["已知实体", next.users, "画像与关系的起点"],
      [
        "后台运行",
        next.jobs.filter((j) => j.state === "running").length,
        "压缩 / 审计 / 索引",
      ],
    ]
      .map(
        (x) =>
          '<div class="stat"><span class="muted">' +
          x[0] +
          "</span><b>" +
          x[1] +
          "</b><small>" +
          x[2] +
          "</small></div>",
      )
      .join("");
    const max = Math.max(1, ...next.levels.map((l) => l.count));
    $("#levels").innerHTML = next.levels.length
      ? next.levels
          .map(
            (l) =>
              '<div class="level"><strong>' +
              (l.level === 100 ? "永久" : "L" + l.level) +
              '</strong><div class="bar"><i style="width:' +
              Math.max(3, (100 * l.count) / max) +
              '%"></i></div><small>' +
              l.active +
              " 活跃记忆 / " +
              l.count +
              "</small></div>",
          )
          .join("")
      : empty("记忆空间已准备好");
    $("#recent").innerHTML = tasksHtml(next.jobs.slice(0, 3));
    bindJobButtons();
    $("#jobs").innerHTML = tasksHtml(next.jobs);
    bindJobButtons();
    for (const id of ["session", "jobSession"]) {
      const e = $("#" + id),
        value = e.value;
      e.innerHTML =
        (id === "session" ? '<option value="">全部会话</option>' : "") +
        next.sessions
          .map(
            (s) =>
              '<option value="' +
              esc(s) +
              '">' +
              esc(
                next.session_names?.[s] ? next.session_names[s] + " · " + s : s,
              ) +
              "</option>",
          )
          .join("");
      if ([...e.options].some((o) => o.value === value)) e.value = value;
    }
    if (changed && !$("#editor").open) {
      if (tab === "archives") await loadArchives();
      if (tab === "profiles") await loadFacts();
      if (tab === "names" && !$("#nameEditor").open) await loadNames();
    }
    if (config && next.config_revision !== config.revision && !configDirty)
      await loadConfig();
  } catch (e) {
    $("#connection").textContent = "连接中断 · 自动重试";
    fail(e);
  }
}
async function selectTab(name) {
  tab = name;
  if (name !== "profiles") {
    resetGraphZoom(document.querySelector("#relations"));
    clearGraphFocus();
  }
  $$(".view").forEach((e) => e.classList.toggle("hide", e.id !== name));
  $$("[data-tab]").forEach((e) =>
    e.setAttribute("aria-current", e.dataset.tab === name ? "page" : "false"),
  );
  const titles = {
    home: ["记忆，在这里生长", "保留经历的细节，也记住彼此的联结。"],
    archives: ["每段经历，都有来处", "检索、编辑，或沿着存档逐层回到最初。"],
    profiles: ["记住你，也认识自己", "关系、偏好、约定，汇成有依据的画像。"],
    tasks: ["让记忆，慢慢沉淀", "在后台压缩、审计与合并，不打断当下的对话。"],
    trash: ["离开上下文的，也还在这里", "回收站与冷归档：还原、查看或编辑。"],
    names: ["名字会改变，彼此仍相识", "以稳定ID连接现在与曾经的称呼。"],
    health: ["谁会先被下沉", "分数、阈值与上浮下沉的理由，一目了然。"],
    settings: ["按你的节奏，整理记忆", "每一项配置，保存即生效。"],
  };
  $("#title").textContent = titles[name][0];
  $("#subtitle").textContent = titles[name][1];
  if (name === "names") {
    await loadNames();
    await maybeAskNameBatch();
  }
  if (name === "archives") await loadArchives();
  if (name === "profiles") await loadFacts();
  if (name === "trash") await loadTrash();
  if (name === "settings" && !configDirty) await loadConfig();
  saveDraft();
}
// v2.18.19：给档案浏览加一个"显示工具步"开关 ✓（默认关 ✓）
// bot 主被动召回**永远**看不到工具步 ✗ —— 这里只是让**你**能翻出来看 ✓
function ensureToolToggle() {
  if (document.querySelector("#includeTools")) return;
  const anchor = document.querySelector("#includeGlobal");
  const box = anchor && anchor.closest("label");
  if (!box) return;
  const wrap = document.createElement("label");
  wrap.className = box.className;
  wrap.innerHTML =
    '<input type="checkbox" id="includeTools"> <span>显示工具步</span>';
  box.insertAdjacentElement("afterend", wrap);
  wrap.querySelector("input").addEventListener("change", () => loadArchives());
}
// v2.18.64：再给档案浏览加一个"显示历史存档"开关 ✓（**默认开** ✓）
// 它负责显示/隐藏「历史存档」与「冷归档 · 仅按ID可读」这两类卡片 ✓
function ensureHistoryToggle() {
  if (document.querySelector("#includeHistory")) return;
  const anchor = document.querySelector("#includeTools");
  const box = anchor && anchor.closest("label");
  if (!box) return;
  const wrap = document.createElement("label");
  wrap.className = box.className;
  wrap.innerHTML =
    '<input type="checkbox" id="includeHistory" checked> <span>显示历史存档</span>';
  box.insertAdjacentElement("afterend", wrap);
  wrap.querySelector("input").addEventListener("change", () => {
    offset = 0;
    loadArchives();
  });
}
async function loadArchives() {
  ensureToolToggle();
  ensureHistoryToggle();
  const selectedSid = $("#session").value;
  const q = {
    sid: selectedSid,
    include_global: $("#includeGlobal").checked,
    include_tools: !!(document.querySelector("#includeTools") || {}).checked,
    // v2.18.64：默认**显示**历史存档 ✓（元素尚未创建时也按 true 走 ✓）
    include_history: (
      document.querySelector("#includeHistory") || { checked: true }
    ).checked,
    keyword: $("#keyword").value,
    prompt: $("#semantic").value,
    offset,
    limit: 20,
  };
  if ($("#level").value !== "") q.level = Number($("#level").value);
  if ($("#after").value) q.start = new Date($("#after").value).getTime() / 1000;
  if ($("#before").value) q.end = new Date($("#before").value).getTime() / 1000;
  const data = await api("/search", q);
  total = data.total;
  Object.assign(displayNames, data.names || {});
  $("#archiveCards").innerHTML = data.items.length
    ? data.items
        .map(
          (r) =>
            '<article class="card"><div class="row"><span class="tag">' +
            (r.permanent ? "永久记忆" : "L" + r.level) +
            "</span>" +
            // ⚠️ 别在这里再加"状态类"标签 ✗✓ —— 卡片 footer 已经在显示它了 ✓
            // （冷归档 · 仅按ID可读 / 活跃记忆 / 历史存档 ✓ 既有措辞 ✓ 别再发明同义词 ✗）
            (selectedSid && r.sid !== selectedSid
              ? '<span class="tag">跨会话</span>'
              : "") +
            "<small>" +
            date(r.end) +
            "</small></div><p>" +
            // v2.18.65：不能只靠 summary ✗（摘要为空的记录卡片会是一片空白 ✓
            // 实测 /search 同时返回 content ⇒ 回退即可）
            esc(r.summary || r.content || r.preview || "") +
            '</p><div class="meta">' +
            esc(displayLabel(r.sid)) +
            "<br>" +
            esc(r.users.map(displayLabel).join(" · ")) +
            "</div><footer><small>" +
            (r.cold
              ? "冷归档 · 仅按ID可读"
              : r.active
                ? "活跃记忆"
                : "历史存档") +
            "</small>" +
            // ★ 2026-12-09（用户要求）：永久记忆卡片上的锁定开关
            //   锁住 ⇒ 后台整理 / 模型都不会把它移出活跃（只有人能手动移出）
            (r.permanent
              ? '<button class="lock' +
                (r.locked ? " is-locked" : "") +
                '" data-lock="' +
                esc(r.id) +
                '" data-locked="' +
                (r.locked ? "1" : "0") +
                '" data-rev="' +
                esc(String(r.revision || 1)) +
                '" aria-pressed="' + (r.locked ? "true" : "false") +
                '" title="' +
                (r.locked
                  ? "已锁定：后台整理与模型都不会修改它或移出活跃（点一下解锁）"
                  : "锁定：后台整理与模型都不会修改它或移出活跃") +
                '">' +
                lockIcon(!!r.locked) +
                "<span>" + (r.locked ? "已锁定" : "锁定") + "</span>" +
                "</button>"
              : "") +
            '<button data-open="' +
            esc(r.id) +
            '">查看与编辑 ↗</button></footer></article>',
        )
        .join("")
    : empty("没有找到这段记忆");
  $$("[data-open]").forEach(
    (e) => (e.onclick = () => guard(() => openRecord(e.dataset.open))),
  );
  $$("[data-lock]").forEach(
    (e) =>
      (e.onclick = (ev) => {
        ev.stopPropagation();
        guard(() =>
          toggleRecordLock(e.dataset.lock, e.dataset.locked !== "1", Number(e.dataset.rev)),
        );
      }),
  );
  $("#pageInfo").textContent =
    (total ? offset + 1 : 0) +
    "–" +
    Math.min(offset + 20, total) +
    " / " +
    total;
  $("#prev").disabled = offset === 0;
  $("#next").disabled = offset + 20 >= total;
}
// ★ 2026-12-09（用户要求）：锁定图标不用 emoji，改成与面板同风格的内联 SVG
//   （emoji 在不同系统/字体下宽度与颜色都不可控 ✗ 面板其它图标都是描边风格 ✓）
function lockIcon(locked) {
  return (
    '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true">' +
    '<rect x="4.5" y="10.5" width="15" height="10" rx="2.5"/>' +
    (locked
      ? '<path d="M8 10.5V7.8a4 4 0 0 1 8 0v2.7"/>'
      : '<path d="M8 10.5V7.8a4 4 0 0 1 7.7-1.5"/>') +
    "</svg>"
  );
}

// 永久记忆可编辑字段（类别 / 重要度）—— 后端 records 一直有这两列，
// 但前端此前只在"事实"里给编辑框 ✗ ⇒ 永久记忆既不能分类也不能调重要度 ✓
const RECORD_CATEGORIES = [
  ["", "未分类"],
  ["event", "日常经历"],
  ["fact", "关键事实"],
  ["preference", "偏好习惯"],
  ["commitment", "约定任务"],
  ["relationship", "人物关系"],
  ["profile", "人物画像"],
  ["resource", "资源线索"],
  ["self", "自我认知"],
  ["common", "常识/世界"],
];

function recordFieldsHtml(row) {
  const cat = row ? String(row.category || "") : "";
  const imp = row && row.importance ? Number(row.importance) : 8;
  return [
    '<label class="field"><span>类型</span><select data-rfield="category">' +
      RECORD_CATEGORIES.map(
        ([v, n]) =>
          '<option value="' + v + '"' + (cat === v ? " selected" : "") + ">" + n + "</option>",
      ).join("") +
      "</select></label>",
    '<label class="field"><span>重要度（1–10）</span><select data-rfield="importance">' +
      Array.from({ length: 10 }, (_, i) => i + 1)
        .map(
          (n) =>
            '<option value="' + n + '"' + (imp === n ? " selected" : "") + ">" + n +
            // ★ 永久记忆**本来就是每轮常驻** ⇒ 不能照抄事实的"优先常驻"（会误导）✗
            //   影响（① 预算不足时谁先被裁 ② 自动整理的挑选顺序）写在字段下方说明里，
            //   选项本身不再加后缀（用户要求：不要每个数字都挂一句）✓
            "</option>",
        )
        .join("") +
      "</select></label>" +
      '<small class="wide">永久记忆每轮都会进上下文；数值越高，' +
      "超出预算时越晚被裁、被自动整理挑中的越靠后。</small>",
  ].join("");
}

function recordFieldsPatch() {
  const out = {};
  $$("#recordFields [data-rfield]").forEach((e) => {
    if (e.type === "checkbox") {
      out[e.dataset.rfield] = !!e.checked;
    } else {
      out[e.dataset.rfield] =
        e.dataset.rfield === "importance" ? Number(e.value) : e.value;
    }
  });
  return out;
}

// ★ 2026-12-09（用户要求）：永久记忆锁定开关（卡片 / 详情共用）
//   锁定只挡「自动整理 + 模型动作」；用户手动移出仍然允许（会二次确认）
async function toggleRecordLock(id, locked, revision) {
  await api("/edit", {
    kind: "record",
    target: id,
    revision,
    patch: { locked: !!locked },
    reason: locked ? "WebUI 手动锁定永久记忆" : "WebUI 手动解锁永久记忆",
  });
  toast(
    locked
      ? "已锁定：后台整理与模型都不会再把它移出活跃记忆"
      : "已解锁：这条会重新参与自动整理",
  );
  // 卡片与详情都刷新（详情打开时 current 是那条记录）
  if (current && current.kind === "record" && current.row && current.row.id === id) {
    current.row.locked = locked ? 1 : 0;
    current.row.revision = (current.row.revision || 1) + 1;
    renderRecord();
  }
  if (tab === "archives") await loadArchives();
}
let trashKind = "facts";
let trashOffset = 0;
const TRASH_KINDS = {
  facts: { button: "#trashFacts", cards: "#trashCards" },
  records: { button: "#trashRecords", cards: "#trashCards" },
  cold: { button: "#trashCold", cards: "#trashCards" },
};
function setTrashKind(kind) {
  trashKind = kind;
  trashOffset = 0;
  Object.entries(TRASH_KINDS).forEach(([key, value]) =>
    $(value.button).setAttribute("aria-pressed", String(key === kind)),
  );
  $("#trashKeyword").placeholder =
    kind === "facts" ? "按事实内容搜索…" : "按存档摘要搜索…";
}
async function loadTrash() {
  const q = new URLSearchParams({
    kind: trashKind,
    keyword: $("#trashKeyword").value,
    offset: trashOffset,
  });
  const data = await api("/trash?" + q);
  Object.assign(displayNames, data.names || {});
  // v2.18.65：把"什么时候算冷归档"讲清楚（以前靠猜 ✗）
  const totals = data.totals || {};
  $("#trashFacts").textContent = "事实" + (totals.facts ? " " + totals.facts : "");
  $("#trashRecords").textContent =
    "存档（已删除）" + (totals.records ? " " + totals.records : "");
  $("#trashCold").textContent =
    "冷归档（仍生效）" + (totals.cold ? " " + totals.cold : "");
  const note = $("#trashNote");
  if (note)
    note.textContent =
      {
        facts: "被审计撤回或合并掉的事实；「还原」后会重新参与检索。",
        records:
          "这些记录已经删掉（离开上下文），原文还在库里；点「还原到上下文」就回到检索。",
        cold: "这些记录没有被删，只是正文搬去了独立冷库；「查看与编辑」照常能读全文，召回也不受影响。",
      }[trashKind] || "";
  // 冷归档那四个按钮是**全局操作** ⇒ 只在冷归档页签时显示（以前常驻 ⇒ 看着像属于当前列表 ✗）
  const coldTools = $("#coldTools");
  if (coldTools) coldTools.classList.toggle("hide", trashKind !== "cold");
  $("#trashCards").innerHTML = data.items.length
    ? data.items
        .map((row, i) => {
          const facts = trashKind === "facts";
          const cold = trashKind === "cold";
          const tag = facts
            ? labels[row.category] || row.category
            : cold
              ? "冷归档"
              : row.permanent
                ? "永久记忆"
                : "L" + row.level;
          const head = facts
            ? esc(displayLabel(row.subject))
            : esc(displayLabel(row.sid));
          const body = facts
            ? row.content
            : row.content || row.summary || row.preview;
          // v2.18.65：状态词统一（以前"存档"页签的卡片写着"历史存档"✗ 看不出区别）
          const status = facts
            ? null
            : cold
              ? "冷归档 · 正文在冷库"
              : row.deleted
                ? "已删除 · 可还原"
                : "历史存档";
          const meta = [
            facts ? "重要度 " + row.importance : null,
            facts ? esc(row.reason ? "依据：" + row.reason : "") : null,
            status,
            date(row.start || row.created),
            row.removed_at ? "离开上下文 " + date(row.removed_at) : null,
          ]
            .filter(Boolean)
            .join(" · ");
          return (
            '<article class="card"><div class="row"><span class="tag">' +
            esc(tag) +
            '</span><strong>' +
            head +
            "</strong></div><p>" +
            esc(body) +
            '</p><p class="muted">' +
            meta +
            "</p><footer>" +
            (cold
              ? '<button class="primary" data-trashrestore="' +
                i +
                '">取回上下文</button>'
              : '<button class="primary" data-trashrestore="' +
                i +
                '">还原到上下文</button>') +
            '<button data-trashtarget="' +
            i +
            '">查看与编辑</button>' +
            '<button class="danger" data-trashpurge="' +
            i +
            '">彻底删除</button></footer></article>'
          );
        })
        .join("")
    : empty("回收站是空的");
  $$("[data-trashrestore]").forEach(
    (b) =>
      (b.onclick = () =>
        guard(async () => {
          const row = data.items[Number(b.dataset.trashrestore)];
          await api("/trash/restore", {
            kind:
              trashKind === "facts"
                ? "fact"
                : trashKind === "cold"
                  ? "cold"
                  : "record",
            target: row.id,
          });
          toast(trashKind === "cold" ? "已取回上下文" : "已从回收站还原");
          await loadTrash();
        })),
  );
  $$("[data-trashtarget]").forEach(
    (b) =>
      (b.onclick = () =>
        guard(() => {
          const row = data.items[Number(b.dataset.trashtarget)];
          return trashKind === "facts"
            ? openFact({ id: row.id })
            : openRecord(row.id);
        })),
  );
  $$("[data-trashpurge]").forEach(
    (b) =>
      (b.onclick = () =>
        guard(async () => {
          const row = data.items[Number(b.dataset.trashpurge)];
          const kind = trashKind === "facts" ? "fact" : "record";
          const summary =
            trashKind === "facts"
              ? row.content
              : row.content || row.summary || row.preview;
          await askPurge(kind, row.id, summary);
        })),
  );
  $("#trashPage").textContent =
    (data.total ? trashOffset + 1 : 0) +
    "–" +
    Math.min(trashOffset + 50, data.total) +
    " / " +
    data.total;
  $("#trashPrev").disabled = trashOffset === 0;
  $("#trashNext").disabled = trashOffset + 50 >= data.total;
}
for (const [key, value] of Object.entries(TRASH_KINDS))
  $(value.button).onclick = () =>
    guard(() => {
      setTrashKind(key);
      return loadTrash();
    });
$("#trashSearch").onclick = () =>
  guard(() => {
    trashOffset = 0;
    return loadTrash();
  });
$("#trashKeyword").onkeydown = (e) => {
  if (e.key === "Enter") $("#trashSearch").click();
};
$("#trashPrev").onclick = () =>
  guard(() => {
    trashOffset = Math.max(0, trashOffset - 50);
    return loadTrash();
  });
$("#trashNext").onclick = () =>
  guard(() => {
    trashOffset += 50;
    return loadTrash();
  });

function askPurge(kind, target, summary) {
  return new Promise((resolve) => {
    const dialog = $("#purgeDialog");
    $("#purgeTitle").textContent = "彻底删除？";
    $("#purgeBody").textContent = summary || target;
    $("#purgeNext").classList.remove("hide");
    $("#purgeConfirm").classList.add("hide");
    $("#purgeNext").onclick = () => {
      // 第二次确认：这一步才真正执行
      $("#purgeTitle").textContent = "最后确认：不可撤销";
      $("#purgeNext").classList.add("hide");
      $("#purgeConfirm").classList.remove("hide");
    };
    $("#purgeCancel").onclick = () => {
      dialog.close();
      resolve(false);
    };
    $("#purgeConfirm").onclick = () =>
      guard(async () => {
        await api("/trash/purge", { kind, target });
        dialog.close();
        toast("已彻底删除");
        resolve(true);
        await loadTrash();
      });
    dialog.showModal();
  });
}

/* ★ 2026-09-18：补上体检页渲染 ✓（含用户反馈的两点修复 ✓）
   ① 卡死：原来一次渲染**全部 300 条** ✗ 每次点 ± / 删除后都要重建 300 张卡 ⇒ 浏览器未响应
      ⇒ 改为**分页 50 条**（与「记忆存档」页一致 ✓）
   ② 信息太少：原来只有 重要度/分数/年龄 + 删除 ✗ 用户不好判断
      ⇒ 逐字对齐**正常事实卡片**的结构（类别 tag / 显示名 / 内容 / 元信息）
        并**点击卡片 = 打开编辑器**（= openFact ✓ 可改内容/重要度/标签/删除 ✓）
   后端接口：GET /fact_health ✓ → {threshold, count, now, rows:[{id,sid,subject,content,
   category,importance,rotate_used,age_days,score,sunk,never_sink}]} ✓ */
const HEALTH_PAGE = 50;
let healthRows = [];
let healthPage = 0;
let healthTotal = 0;

async function loadHealth(page) {
  const meta = $("#healthMeta"), box = $("#healthList");
  if (!meta || !box) return;
  const p = Math.max(0, Number(page) || 0);
  meta.textContent = "正在加载…";
  // ★ 2026-09-19（用户实测）：先点体检页时卡片只显示 `qq:2141951927` ✗
  //   根因：昵称表 displayNames 是**懒加载**的，只有"名字页/关系页"会补载 ✓
  //   ⇒ 这里先补一次 ✓（静默 ✓ 拿不到也不影响主流程 ✓）
  //   ★★ 2026-09-19 二改：必须给**超时上限** ✗ —— ensureNames 有可能卡住不发请求
  //      实测症状就是：整页永远停在"正在加载…"，切到别的页再切回来才出内容 ✓
  await Promise.race([
    Promise.resolve().then(() => ensureNames()).catch(() => {}),
    new Promise((r) => setTimeout(r, 1500)),
  ]);
  let d;
  try {
    // ★ 服务端分页：只拉**本页 50 条**（原来一次 300 行 = 189.5 KB ✗ 用户实测"加载太久"）
    d = await api("/fact_health?limit=" + HEALTH_PAGE + "&offset=" + p * HEALTH_PAGE);
  } catch (e) {
    meta.textContent = "加载失败：" + e.message;
    return;
  }
  healthRows = (d && d.rows) || [];
  healthTotal = d && d.count != null ? d.count : healthRows.length;
  healthPage = p;
  const thr = d && d.threshold != null ? d.threshold : 12;
  const sunk = healthRows.filter((f) => f.sunk).length;
  meta.textContent =
    "共 " + healthTotal + " 条事实；阈值 " + thr + "，本页 " + sunk + " 条会下沉。" +
    "分数低的排在前面；点卡片即可编辑（内容 / 重要度 / 标签 / 删除），重要度 ±1 是上浮手段。" +
    "每页 " + HEALTH_PAGE + " 条。";
  paintHealth();
}

function paintHealth() {
  const box = $("#healthList");
  if (!box) return;
  const pages = Math.max(1, Math.ceil(healthTotal / HEALTH_PAGE));
  const start = healthPage * HEALTH_PAGE;
  box.innerHTML = healthRows.length
    ? healthRows.map((f, i) => healthCard(f, start + i)).join("") +
      '<div class="pager"><button data-hpage="prev">上一页</button>' +
      "<small>" + (healthPage + 1) + " / " + pages + "</small>" +
      '<button data-hpage="next">下一页</button></div>'
    : '<p class="muted">暂无事实 ✓</p>';
  $$("#healthList [data-hidx]").forEach((e) => {
    e.onclick = (ev) => {
      if (ev.target.closest("button")) return;
      const row = healthRows[Number(e.dataset.hidx) - start];
      if (row) guard(() => openFact(row));
    };
  });
  $$("#healthList [data-hpage]").forEach((e) => {
    e.onclick = () => guard(() => loadHealth(healthPage + (e.dataset.hpage === "next" ? 1 : -1)));
  });
}

function healthCard(f, idx) {
  // ★ 与「事实卡片」显示**完全一样的东西** ✓ 只多出本页特有的：
  //   分数 / 被用次数 / 年龄 / 本轮下沉·永不沉 标签 / 重要度 ±1 快捷上浮 ✓
  const imp = f.importance != null ? f.importance : 5;
  // ★ 2026-09-23：被用次数按 60 天半衰期衰减 ⇒ 顺带把"最近被用"标出来 ✓
  const usedAgo = f.rotate_used_at
    ? "（最近 " + Math.max(0, Math.round((Date.now() / 1000 - f.rotate_used_at) / 86400)) + " 天前）"
    : "";
  // ★ 2026-09-19（用户）：拿不到时间就**什么都不显示** ✓
  //   不要写"时间未知"这种占位 ✓（占地方又没信息）
  const age = f.age_days != null ? f.age_days + " 天前" : "";
  const sinkTags =
    (f.sunk ? '<span class="tag">本轮下沉</span>' : "") +
    (f.never_sink ? '<span class="tag">永不沉</span>' : "");
  const cat = f.category != null ? labels[f.category] || f.category : "其他";
  const tagLine = (f.tags || []).join(" · ");
  const notice =
    (f.rewrite_pending
      ? '<div class="notice">待整理 ' + esc(String(f.rewrite_attempts || 0)) +
        "/3：这条是「模型输出不可用 → 按时间拼接」的产物。下一轮审计会还原来源、重新合并；" +
        '也可以点维护面板的「重整理待处理事实」立刻排队。</div>'
      : "") +
    ((f.relation_warnings || []).length
      ? '<div class="notice">待审校：' +
        esc((f.relation_warnings || []).map((w) => w.reason).join("；")) +
        "。该连线未用于关系召回。</div>"
      : "");
  const reason = (f.reason ? "事实依据：" + f.reason : "") +
    (f.scenario ? " · 场景：" + f.scenario : "");
  const hist = (f.edit_history || []).length
    ? '<p class="muted">最近审校：' + esc(f.edit_history[0].reason) + " · " +
      date(f.edit_history[0].created) + "</p>"
    : "";
  return (
    '<article class="card" data-hidx="' + idx + '" title="点击编辑这条事实">' +
    '<div class="row"><span class="tag">' + esc(cat) + "</span>" + commonScopeTag(f) + "<strong>" +
    esc(displayLabel(f.subject)) + "</strong></div>" +
    "<p>" + esc(f.content) + "</p>" +
    (tagLine ? "<small>" + esc(tagLine) + "</small>" : "") +
    notice +
    (reason ? '<p class="muted">' + esc(reason) + "</p>" : "") +
    hist +
    "<small>重要度 " + imp + " · 分数 " + f.score + " · 被用 " + (f.rotate_used || 0) +
    " 次" + usedAgo + (age ? " · " + age : "") + " " + sinkTags + "</small>" +
    "<footer><small>" + ((f.sources || []).length) + " 个来源</small>" +
    '<button data-imp="' + f.id + '" data-delta="-1">－</button>' +
    '<button data-imp="' + f.id + '" data-delta="1">＋</button>' +
    '<button data-del="' + f.id + '">删除</button>' +
    '<button data-hidx="' + idx + '">编辑事实</button>' +
    "</footer></article>"
  );
}

async function loadFacts() {
  const byContent = $("#factContent").checked;
  const q = new URLSearchParams({
    subject: byContent ? "" : $("#subject").value,
    keyword: byContent ? $("#subject").value : "",
    category: $("#category").value,
    offset: factOffset,
  });
  shownFacts = await api("/facts?" + q);
  for (const f of shownFacts) Object.assign(displayNames, f.names || {});
  renderFactCards(shownFacts);
  renderGraph();
  $("#factPage").textContent = "第 " + (factOffset / 100 + 1) + " 页";
  $("#factPrev").disabled = factOffset === 0;
  $("#factNext").disabled = shownFacts.length < 100;
}
// ★ 2026-10-10：自我认知门槛的**当前生效值**（面板配置；读不到回落 6 ✓）
//   卡片上的低值高亮必须跟着配置走 ✗→✓（否则你把门槛改成 4 了，卡片还按 6 标色 ✗）
function selfFactMax() {
  const v = config && config.settings ? config.settings.self_fact_max_importance : 6;
  const n = Number(v);
  return Number.isFinite(n) ? n : 6;
}

function commonScopeTag(f) {
  if (!f || f.category !== "common") return "";
  const label = f.common_scope === "field" ? "场域" : "世界";
  return '<span class="tag">' + esc(label) + "</span>";
}

function renderFactCards(list) {
  $("#factCards").innerHTML = list.length
    ? list
        .map(
          (f, i) =>
            `<article class="card"><div class="row"><span class="tag">${esc(labels[f.category])}</span>${commonScopeTag(f)}${f.self_fact ? '<span class="tag self-tag" title="这条事实的来源是助手自己（不是用户说的）">自我</span>' : ""}${f.recall_filtered ? '<span class="tag filt-tag" title="重要度 ≤ ' + (f.self_threshold ?? selfFactMax()) + ' 的自我事实不参与召回/被动注入；面板与主动检索仍可查">不参与召回</span>' : ""}<span class="tag imp${f.importance != null && Number(f.importance) <= selfFactMax() ? " imp-low" : ""}" title="重要度（1–10）：越高越优先常驻；bot 自己的事实若 ≤「自我认知事实召回门槛」则不参与召回 ✓">重要度 ${esc(f.importance == null ? "—" : String(f.importance))}</span><strong>${esc(displayLabel(f.subject))}</strong></div><p>${esc(f.content)}</p><small>${esc((f.tags || []).join(" · "))}</small>${f.rewrite_pending ? '<div class="notice">待整理 ' + esc(String(f.rewrite_attempts || 0)) + '/3：这条是「模型输出不可用 → 按时间拼接」的产物。下一轮审计会还原来源、重新合并；也可以点维护面板的「重整理待处理事实」立刻排队。</div>' : ""}${f.relation_warnings?.length ? '<div class="notice">待审校：' + esc(f.relation_warnings.map((w) => w.reason).join("；")) + "。该连线未用于关系召回。</div>" : ""}<p class="muted">${esc(f.reason ? "事实依据：" + f.reason : "")}${esc(f.scenario ? " · 场景：" + f.scenario : "")}</p>${f.edit_history?.length ? '<p class="muted">最近审校：' + esc(f.edit_history[0].reason) + " · " + date(f.edit_history[0].created) + "</p>" : ""}<footer><small>${(f.sources || []).length} 个来源</small><button data-fact="${i}">编辑事实</button></footer></article>`,
        )
        .join("")
    : empty("画像还在形成");
  $$("[data-fact]").forEach(
    (e) =>
      (e.onclick = () => guard(() => openFact(list[Number(e.dataset.fact)]))),
  );
}
function showEditor() {
  $$(".dialog-error").forEach((e) => e.remove());
  $("#deleteConfirm").classList.add("hide");
  if (!$("#editor").open) $("#editor").showModal();
  $("#editText").focus();
}
async function openRecord(id) {
  current = {
    kind: "record",
    row: await api("/memory/" + encodeURIComponent(id)),
  };
  renderRecord();
  showEditor();
}
function renderRecord() {
  const r = current.row;
  $("#editorTitle").textContent =
    "记忆详情 · " + (r.permanent ? "永久" : "L" + r.level);
  $("#editorMeta").textContent =
    displayLabel(r.sid) +
    " · " +
    r.users.map(displayLabel).join(" / ") +
    " · " +
    date(r.start) +
    " — " +
    date(r.end);
  $("#editLabel").textContent = "可编辑摘要（原文保留：只剥掉协议外壳与思考块）";
  $("#editText").value = r.summary;
  // v2.18.65：没有摘要的记录 ⇒ 给一句说明（只改提示 ✓ **不动数据** ✓）
  // 不拿 content 预填 ✗ —— 那会让"保存"把原文误写成摘要 ✗
  $("#editText").placeholder = r.summary
    ? ""
    : "这条没有摘要（卡片与列表会自动显示原文）…";
  // ★ 2026-12-09：永久记忆也有类型/重要度（后端 records 一直有），补上编辑框
  $("#recordFields").classList.remove("hide");
  $("#recordFields").innerHTML = recordFieldsHtml(r);
  $("#factFields").classList.add("hide");
  if ($("#saveEdit")) $("#saveEdit").textContent = "保存修改";
  $("#sources").classList.remove("hide");
  $("#sourceText").textContent =
    r.content +
    "\n\n旧插件来源\n" +
    JSON.stringify(r.legacy_sources || [], null, 2);
  // ★ 2026-09-29（用户实测）：记录详情此前**不管理** #delete 显隐 ✗
  //   ⇒ 从「新增记忆」流程后进记录详情，可能没有删除按钮 ✗
  //   （openFact/任务明细是 remove ✓ newMemory 是 hide ✓ 这里补齐同一套 ✓）
  $("#delete").classList.remove("hide");
  renderVersions("record", r.id, r.revision, r.versions || []);
  $("#sourceLinks").innerHTML = r.children
    .map(
      (id) =>
        '<button data-child="' +
        esc(id) +
        '">读取子存档 ' +
        esc(id.slice(0, 14)) +
        "…</button>",
    )
    .join("");
  $$("[data-child]").forEach(
    (e) => (e.onclick = () => guard(() => openRecord(e.dataset.child))),
  );
  $("#forget").classList.toggle("hide", !r.permanent);
  $("#forget").textContent = r.active ? "移出活跃记忆" : "恢复到活跃记忆";
  // ★ 2026-12-09（用户要求）：详情里也能锁定/解锁（与卡片同一个 API）
  // 按钮写在 index.html 里（动态创建会在弹窗重渲染后丢失 ✗）
  const lockBtn = $("#lockRecord");
  if (lockBtn) {
    lockBtn.classList.toggle("hide", !r.permanent);
    lockBtn.classList.toggle("is-locked", !!r.locked);
    lockBtn.setAttribute("aria-pressed", r.locked ? "true" : "false");
    lockBtn.innerHTML =
      lockIcon(!!r.locked) +
      "<span class=\"lock-tx\">" +
      (r.locked ? "已锁定（不会被自动整理修改或移出）" : "锁定：禁止自动修改/移出") +
      "</span>";
    lockBtn.title = r.locked
      ? "点一下解除锁定，之后会重新参与自动整理"
      : "锁定后，后台整理与模型都不会把它移出活跃记忆";
    lockBtn.onclick = () =>
      guard(() => toggleRecordLock(r.id, !r.locked, r.revision));
  }
  // v2.18.19：**常驻的永久记忆**多给一个按钮 ✓ —— 无视 14 天冷却，只对这一条重跑整理 ✓
  // 用途：用户觉得不准、或想再提取一次事实 ✓（整理动作里含 extract=用 facts 提炼 ✓）
  // 按钮**动态创建** ✗ 不动 HTML ✓（避免改 HTML 结构 ✓ 与工具步开关同一套做法 ✓）
  let re = $("#reextract");
  if (!re && $("#forget")) {
    re = document.createElement("button");
    re.id = "reextract";
    re.className = "quiet";
    re.textContent = "重新提取事实";
    $("#forget").insertAdjacentElement("afterend", re);
  }
  // ★ 2026-09-19（用户要求）：同风格弹窗 ⇒ 让用户选"按规则"还是"完全重新提取"
  //   完全重新提取 = 本次**不允许 keep** ⇒ 一定会给出动作（不会再"点了没反应"）
  //   用仓库既有的 <dialog class="dialog"> + 既有 class ✓ 保持风格一致
  const askReextractMode = () =>
    new Promise((resolve) => {
      const d = document.createElement("dialog");
      d.className = "dialog";
      d.innerHTML =
        '<div class="panel-title"><h2>重新提取事实</h2>' +
        '<button id="reClose" aria-label="关闭">×</button></div>' +
        '<p class="muted">这会针对这一条常驻记忆重新核对它与原文的关系。</p>' +
        '<label class="field tidy-opt"><input type="radio" name="remode" value="rule">' +
        '<span>按规则整理<small class="muted">模型可以判定"这条不用动"，token 花得更少</small></span></label>' +
        '<label class="field tidy-opt"><input type="radio" name="remode" value="rebuild" checked>' +
        '<span>完全重新提取<small class="muted">本次不允许保留原样，一定会给出处理动作；token 花得更多。这条一定会离开活跃记忆（信息会落成事实保留）；想让它继续活跃请选「按规则整理」。</small></span></label>' +
        '<div class="actions"><button id="reCancel">取消</button>' +
        '<button id="reOk" class="primary">开始</button></div>';
      document.body.appendChild(d);
      const done = (v) => {
        d.close();
        d.remove();
        resolve(v);
      };
      d.querySelector("#reClose").onclick = () => done(null);
      d.querySelector("#reCancel").onclick = () => done(null);
      d.querySelector("#reOk").onclick = () => {
        const picked = d.querySelector('input[name="remode"]:checked');
        done(picked ? picked.value : "rebuild");
      };
      d.addEventListener("cancel", (ev) => {
        ev.preventDefault();
        done(null);
      });
      d.showModal();
    });

  if (re) {
    // ★ 2026-09-19（用户实测）：冷归档不参与整理（引擎侧 cold=0 才可整理 ✓）
    //   按钮留着只会点了得到"本次跳过"✗ ⇒ 冷归档时一并隐藏 ✓（卡片自带「冷归档 · 仅按ID可读」= 说明 ✓）
    // ★ 2026-12-09（用户定的规矩）：锁定只挡「自动/模型」；**人工**点单条提取仍然可以
    //   ⇒ 锁定时按钮照常显示，请求里带 manual=true（后端据此允许处理锁定条目）
    //   ⚠️ 文案不要加"（人工）"：那是给用户的解释，放在按钮上反而像另一种功能（用户明确要求）✗
    re.classList.toggle("hide", !r.permanent || !!r.cold);
    re.textContent = "重新提取事实";
    re.onclick = () =>
      guard(async () => {
        const mode = await askReextractMode();
        if (!mode) return;
        await api("/jobs", {
          kind: "tidy",
          sid: r.sid,
          force: true,                 // 无视冷却 ✓
          ids: [r.id],                 // 只这一条 ✓
          rebuild: mode === "rebuild", // 完全重新提取 ⇒ 本次不允许 keep ✓
          manual: true,                // ★ 人工发起 ⇒ 允许处理已锁定条目（自动调度不允许）
        });
        toast(
          mode === "rebuild"
            ? "已开始完全重新提取（这条会离开活跃记忆，信息落成事实保留）· 稍后看任务明细"
            : "已开始重新提取（按规则）· 稍后看任务明细",
        );
        // ★ 用户要求：确认后**不要停留在编辑界面** ⇒ 关弹窗 + 回永久记忆列表并刷新 ✓
        $("#editor").close();
        await poll();
        // 与"保存后"同一套约定 ✓（tab 为模块级变量 ✓ 与既有代码一致 ✓）
        if (tab === "archives") await loadArchives();
        if (tab === "profiles") await loadFacts();
      });
  }
  $("#delete").classList.remove("hide");
}
async function openFact(row) {
  const detail = row.versions
    ? row
    : await api("/fact/" + encodeURIComponent(row.id));
  row = detail;
  current = { kind: "fact", row };
  $("#editorTitle").textContent = "编辑画像事实";
  $("#editorMeta").textContent = row.subject + " · " + row.sid;
  $$("#factFields .revoked").forEach((e) => e.remove());
  if (row.deleted) {
    const hint = document.createElement("p");
    hint.className = "notice revoked";
    hint.textContent =
      "这条事实已不在上下文中（被审计撤回或合并掉了）。可在下方历史版本里点「恢复此版本」还原。";
    $("#factFields").prepend(hint);
  }
  $("#editLabel").textContent = "事实内容";
  $("#editText").value = row.content;
  // ★ 2026-09-29（用户实测）：#reextract 由 renderRecord **动态创建** ⇒ openFact/newMemory
  //   此前完全不碰它 ✗ ⇒ 先开过常驻永久记录、再看事实/新增，按钮会残留，
  //   且它的 onclick 仍是 record 分支的闭包 ⇒ 点了会发错 job ✗（这里统一收起 ✓）
  const reextractEl = $("#reextract");
  if (reextractEl) reextractEl.classList.add("hide");
  $("#recordFields").classList.add("hide");
  $("#factFields").classList.remove("hide");
  $("#factFields").innerHTML = [
    "subject",
    "category",
    "common_scope",
    "importance",     // ★ 2026-10-10：补齐「重要度」——卡片与弹窗此前都没有 ✗
    "reason",
    "scenario",
    "tags",
    "relations",
  ]
    .map(
      (k) =>
        '<label class="field">' +
        esc(
          {
            subject: "实体",
            category: "分类",
            common_scope: "常识作用域",
            importance: "重要度（1–10）",
            reason: "原因",
            scenario: "适用场景",
            tags: "标签（每行一个）",
            relations: "关系（三元组 JSON）",
          }[k],
        ) +
        (k === "importance"
          ? '<select data-field="importance">' +
            Array.from({ length: 10 }, (_, n) => n + 1)
              .map(
                (n) =>
                  '<option value="' +
                  n +
                  '" ' +
                  (Number(row.importance == null ? 5 : row.importance) === n
                    ? "selected"
                    : "") +
                  ">" +
                  n +
                  (n >= 7 ? "（优先常驻）" : "（≤ 自我认知门槛时会被挡下）") +
                  "</option>",
              )
              .join("") +
            "</select>"
          : k === "common_scope"
          ? '<select data-field="common_scope">' +
            [
              ["", "无（非 common）"],
              ["world", "世界"],
              ["field", "场域（仅当前会话）"],
            ]
              .map(
                ([v, n]) =>
                  '<option value="' +
                  v +
                  '" ' +
                  ((row.common_scope || "") === v ? "selected" : "") +
                  ">" +
                  n +
                  "</option>",
              )
              .join("") +
            "</select>"
          : k === "category"
          ? '<select data-field="category">' +
            Object.entries(labels)
              .map(
                ([v, n]) =>
                  '<option value="' +
                  v +
                  '" ' +
                  (row.category === v ? "selected" : "") +
                  ">" +
                  n +
                  "</option>",
              )
              .join("") +
            "</select>"
          : '<textarea data-field="' +
            k +
            '">' +
            esc(
              k === "relations"
                ? JSON.stringify(row[k], null, 2)
                : Array.isArray(row[k])
                  ? row[k].join("\n")
                  : row[k],
            ) +
            "</textarea>") +
        "</label>",
    )
    .join("");
  $("#factFields").insertAdjacentHTML(
    "beforeend",
    '<small class="wide">关系示例：[{"subject":"qq:123","predicate":"朋友","object":"qq:456"}]。只填有证据的完整关系；无法确认时填 []。不要用“认为”代替关系。</small>',
  );
  $("#sources").classList.remove("hide");
  $("#sourceText").textContent =
    "支持来源：" +
    row.sources.join("\n") +
    "\n\n最近修改 / 模型审校：\n" +
    (row.edit_history || [])
      .map((h) => date(h.created) + " · " + h.reason)
      .join("\n");
  $("#sourceLinks").innerHTML = row.sources
    .map(
      (id) =>
        '<button data-child="' +
        esc(id) +
        '">读取证据 ' +
        esc(id.slice(0, 12)) +
        "</button>",
    )
    .join("");
  $$("[data-child]").forEach(
    (e) => (e.onclick = () => guard(() => openRecord(e.dataset.child))),
  );
  renderVersions("fact", row.id, row.revision, row.versions || []);
  $("#forget").classList.add("hide");
  $("#delete").classList.remove("hide");
  showEditor();
}
function newMemory() {
  current = { kind: "new" };
  $("#editorTitle").textContent = "新增永久记忆";
  $("#editorMeta").innerHTML =
    '<label>所属会话 <input id="newSid" placeholder="adapter:dm:user 或 adapter:gm:group" value="' +
    esc($("#session").value || status?.sessions?.[0] || "") +
    '"></label>';
  $("#editLabel").textContent = "值得长久记住的事";
  $("#editText").value = "";
  // 新建不是"修改" => 按钮文案跟着走（编辑态在 renderRecord 里恢复 ✓）
  if ($("#saveEdit")) $("#saveEdit").textContent = "保存";
  // ★ 2026-12-09（用户要求）：新建时就能选类型/重要度/**先锁定**（免得刚保存就被整理走）
  $("#recordFields").classList.remove("hide");
  $("#recordFields").innerHTML = recordFieldsHtml(null);
  // 新建默认不锁；用底部那个"锁定"按钮切换（与编辑界面同一个控件 ✓ 不要两套 ✗）
  current.locked = false;
  $("#factFields").classList.add("hide");
  $("#sources").classList.add("hide");
  $("#forget").classList.add("hide");
  // ★ 2026-12-09（用户要求）：新建也统一用「锁定」按钮，不再另放一个复选框
  //   （两个控件表达同一件事，用户会不知道该点哪个 ✗）
  const nb = $("#lockRecord");
  if (nb) {
    nb.classList.remove("hide");
    nb.classList.toggle("is-locked", !!current.locked);
    nb.setAttribute("aria-pressed", current.locked ? "true" : "false");
    nb.innerHTML =
      lockIcon(!!current.locked) +
      '<span class="lock-tx">' +
      (current.locked ? "已锁定（保存后也不会被自动整理改动）" : "锁定：禁止自动修改/移出") +
      "</span>";
    nb.onclick = () =>
      guard(async () => {
        if (current?.kind === "new") {
          current.locked = !current.locked;
          nb.classList.toggle("is-locked", current.locked);
          nb.setAttribute("aria-pressed", current.locked ? "true" : "false");
          nb.innerHTML =
            lockIcon(current.locked) +
            '<span class="lock-tx">' +
            (current.locked ? "已锁定（保存后也不会被自动整理改动）" : "锁定：禁止自动修改/移出") +
            "</span>";
          return;
        }
        await toggleRecordLock(current.row.id, !current.row.locked, current.row.revision);
      });
  }
  // ★ 2026-09-29（用户实测）：#reextract 由 renderRecord **动态创建** ⇒ openFact/newMemory
  //   此前完全不碰它 ✗ ⇒ 先开过常驻永久记录、再看事实/新增，按钮会残留，
  //   且它的 onclick 仍是 record 分支的闭包 ⇒ 点了会发错 job ✗（这里统一收起 ✓）
  const reextractEl = $("#reextract");
  if (reextractEl) reextractEl.classList.add("hide");
  $("#delete").classList.add("hide");
  showEditor();
}
async function saveEdit(extra) {
  if (current.kind === "new") {
    const extraFields = recordFieldsPatch();
    await api("/memory", {
      sid: $("#newSid").value,
      content: $("#editText").value,
      category: extraFields.category || "",
      importance: Number(extraFields.importance) || 8,
      locked: !!current.locked,
    });
  } else {
    let patch =
      extra ||
      (current.kind === "record"
        ? { summary: $("#editText").value, ...recordFieldsPatch() }
        : { content: $("#editText").value, ...factPatch() });
    if (current.kind === "fact" && !extra) {
      patch.tags = patch.tags.split("\n").filter(Boolean);
      try {
        patch.relations = JSON.parse(patch.relations);
      } catch {
        throw Error("关系必须是 JSON 三元组数组");
      }
    }
    const payload = {
      kind: current.kind,
      target: current.row.id,
      revision: current.row.revision,
      patch,
      reason: "WebUI 人工编辑",
    };
    try {
      await api("/edit", payload);
    } catch (e) {
      // ★ 2026-09-27（用户实测）：从「任务明细」进来的 revision 是**快照时的旧版本号** ✗
      //   ⇒ 必然 409 ✗；而旧文案讲的是"设置被改过" ✗ 且**没有出路按钮** ✗
      //   服务端已支持 force（明确覆盖 ✓ 不透明传 revision ✓）⇒ 这里补第二条出路 ✓
      if (e.status !== 409) throw e;
      if (
        !confirm(
          "这条记忆在别处已经改了（可能被整理、合并或压缩更新过）。\n" +
            "要用你现在的版本覆盖吗？你的输入不会丢。",
        )
      ) {
        return; // 保留编辑器与你的输入 ✓
      }
      await api("/edit", { ...payload, force: true });
    }
  }
  // ★ 2026-10-11（用户实测：保存成功但右下角报 "reading 'row' of null"）✗→✓
  //   原来顺序是：current = null; … 然后 `if (current.row && …)` ✗
  //   ⇒ 必抛 TypeError ⇒ **保存后的收尾全被炸掉**：成功提示看不到、poll/列表不刷新 ✗
  //   （保存本身是成功的 —— API 在更早就调完了 —— 但用户会以为"出错了"✓）
  const savedRow = current.row;          // ★ 先留一份，再清 current ✓
  $("#editor").close();
  current = null;
  saveDraft();
  if (savedRow && savedRow.cold) {
    // ★ 冷归档正文不在热库 ⇒ 改摘要不会动正文，必须讲清楚 ✗（否则用户以为改了正文 ✓）
    toast("摘要已保存 ✓ 冷归档正文要用「取回」才会回到热库 ✓");
  } else {
    toast("已保存，即时生效");
  }
  await poll();
  if (tab === "archives") await loadArchives();
  if (tab === "profiles") await loadFacts();
}
function readConfig() {
  const value = { ...config.settings };
  // ★ 2026-10-14 用户实拍：链的隐藏 input 是 data-key="*_model" + **data-field="*_models"** ✗
  //   原来只读 data-key ⇒ **权威的回退链压根没提交** ✗ ⇒ 保存后链还是旧的、还会被塌缩成一个 ✗
  $$("#configForm [data-key], #configForm [data-field]").forEach((e) => {
    const key = e.dataset.field || e.dataset.key,
      kind = e.dataset.kind;
    value[key] =
      kind === "boolean"
        ? e.checked
        : kind === "array"
          ? e.value.split("\n").filter(Boolean)
          : ["integer", "number"].includes(kind)
            ? Number(e.value)
            : e.value;
  });
  return value;
}
async function loadConfig() {
  config = await api("/config");
  // ★ 2026-10-11（同类隐患排查）：api() 万一带回空/异常 ⇒ `.models` 会抛 ✗
  //   而这行在**启动路径**上 ⇒ 一抛整个面板就废 ✗ ⇒ 可选链 + 回落空数组 ✓
  models = (await api("/models"))?.models || [];
  renderConfig(config.settings);
  configDirty = false;
  $("#dirty").textContent = "配置已同步";
}
function vectorControls() {
  const toggle = document.querySelector("[data-key=semantic_enabled]"),
    select = document.querySelector("[data-key=embedding_model]");
  if (toggle && select) select.disabled = !toggle.checked;
}
// v2.18.15：压缩分批模式是**二选一**的 ✓ 只显示当前模式真正生效的那几个参数 ✓
// ⚠️ 必须用 `.hide` 类 ✗ 不能用 `el.hidden = true` ✓
//    因为 `.field { display: flex }` 会**盖掉** `[hidden]` 的 display:none ✗
//    （实测：真实页面里字段照样显示 ✓ 而 jsdom 测试查的是属性所以没抓到 ✗ 现在测试也改成查类 ✓）
// ⚠️ 这里**不再**插入额外说明 ✓ 字段自带的帮助已经说清了 ✗ 重复显示反而乱 ✓
const BATCH_MODE_FIELDS = {
  rounds: ["compress_rounds"],
  records: ["threshold", "batch_size"],
};
function applyBatchMode() {
  const mode = document.querySelector('[data-key="compress_batch_mode"]');
  if (!mode) return;
  const current = mode.value;
  Object.entries(BATCH_MODE_FIELDS).forEach(([name, keys]) => {
    keys.forEach((key) => {
      const el = document.querySelector('[data-field="' + key + '"]');
      if (el) el.classList.toggle("hide", name !== current);
    });
  });
}
// ★ 2026-10-10（用户要求）：模型回退链的**有序标签编辑器**
//   为什么不用原生多选：① 下拉点完会挤成"一长条"✗ ② 原生多选**不能调序** ✗
//   而回退链的**顺序就是语义**（先试谁、失败换谁）⇒ 必须能上下调序 ✓
//   值格式沿用仓库约定：`data-kind="array"` + 换行分隔 ✓（readConfig 会 split("\n") ✓）
// 每个模型字段只列它该有的类型：3.1.1 的 decision（TypeSafe 决策模型）与 rerank
// 不能混进普通 LLM 下拉（旧实现所有非 embedding 字段都硬编码为 llm）。
function kindsFor(modelKey) {
  if (modelKey === "embedding_model") return ["embedding"];
  if (modelKey === "rerank_model") return ["rerank"];
  if (modelKey === "jev_decision_model") return ["decision"];
  return ["llm"];
}
function kindTag(kind) {
  return kind === "embedding" ? " · 向量"
    : kind === "rerank" ? " · 重排"
    : kind === "decision" ? " · 决策" : "";
}

function modelLabel(m) {
  // ★ 2026-10-12（用户实拍）：显示名会"撞车" —— 同名模型、或同名但类型不同的提供商
  //   ⇒ 面板里两个芯片长得一模一样 ⇒ 分不清、容易删错
  //   后端 /models 给重名条目打了 dup + tag（短标识）⇒ 这里补上，前端才分得清
  let s = (m.name || m.model || m.id) + (m.provider ? " · " + m.provider : "");
  s += kindTag(m.kind);
  if (m.dup && m.tag) s += " · " + m.tag;
  return s;
}
function chainLookup(models) {
  const byRef = new Map();
  models.forEach((m) => {
    byRef.set(m.id, m);
    (Array.isArray(m.legacy) ? m.legacy : []).forEach((x) => {
      if (!byRef.has(x)) byRef.set(x, m);   // 老值（旧引用）也能显示成人话 ✓
    });
  });
  return byRef;
}
// ★ 2026-10-10（用户要求 v2）：模型回退链 = **在"选默认模型"的下拉里直接编**
//   · 收起态（框里）显示 **第 1 档** ＝ 回退链的第一顺位
//   · 点开下拉 ⇒ 每行一个模型；**已选的带序号**（1,2,3…）**并带 ✕ 可直接取消**
//   · 点未选的 ⇒ 追加到链尾；点已选的 ⇒ 取消；↑↓ 微调顺序
//   · 值写两个设置：`*_models`（有序数组，权威）与 `*_model`（＝第 1 档，兼容旧逻辑）
//     ⇒ **框里显示什么，跑的就是什么**（不会偷偷多挂一档）
//   · 最多 10 档（与后端 CHAIN_MAX 一致）
function chainKeyOf(modelKey) {
  return modelKey.replace(/_model$/, "_models");
}
// ★ 2026-10-14（用户实拍严重问题："点恢复默认并保存，切页后模型又变回原来选的" ✗）：
//   模型字段是**成对**的：`*_models`（有序链，权威 ✓）与 `*_model` / `*_model_name`（旧单模型 ✓）
//   而 chainRefsOf 在**链为空时会回退读旧字段**（为兼容老配置 ✓）
//   ⇒ 只清一个的话，另一个会把旧模型**复活** ✗（切页/重载又显示回原样，运行时也照旧用它 ✗）
//   ⇒ 「恢复默认」必须**成对清空** ✓（把这条链路整体交回宿主默认 ✓）
function restoreKeysOf(key) {
  const props = (config.schema && config.schema.properties) || {};
  const out = [key];
  [key.replace(/_(model|model_name)$/, "_models"),
   key.replace(/_models$/, "_model"),
   key.replace(/_models$/, "_model_name")].forEach((k) => {
    if (k && k !== key && props[k]) out.push(k);
  });
  return out.filter((k, i, a) => a.indexOf(k) === i);
}

function chainRefsOf(modelKey, fallbackValue) {
  const arr = (config.settings || {})[chainKeyOf(modelKey)];
  const list = Array.isArray(arr) ? arr : String(arr || "").split("\n");
  const out = [];
  list.forEach((x) => {
    const ref = String(x || "").trim();
    if (ref && !out.includes(ref) && out.length < ((config && config.chain_max) || 10)) out.push(ref);
  });
  const one = String(fallbackValue || "").trim();
  if (!out.length && one) out.push(one);   // 旧配置只有单模型值 ⇒ 当作一档 ✓
  return out;
}
function chainNameOf(ref, lookup) {
  const m = lookup.get(ref);
  return m ? modelLabel(m) : ref + "（旧值）";
}
// ★ 2026-10-12（用户要求）：模型名 + 提供商名 + 撞车后缀会很**长** ✗
//   长到芯片里显示不下 ⇒ 用户看不清到底选了哪个 ✓
//   做法：① 悬停显示完整名（title ✓）② 悬停 / 已选中时**横向滚动**（真 app 里靠 CSS 动画 ✓）
//   结构上放**两份文本**，动画位移 -50% 正好是一份 ⇒ 无缝循环 ✓（经典 marquee ✓）
function marqueeName(text) {
  const safe = esc(text == null ? "" : String(text));
  return '<span class="mmq" title="' + safe + '"><span class="mmq-in">' +
    '<span class="mmq-tx">' + safe + "</span>" +
    '<span class="mmq-tx" aria-hidden="true">' + safe + "</span></span></span>";
}

// 渲染完调用一次：**只有真的放不下才滚** ✓（短名字乱动很难看 ✗）
function markMarquees(root) {
  const scope = root || document;
  if (!scope.querySelectorAll) return;
  scope.querySelectorAll(".mmq").forEach((el) => {
    let wide = false;
    try {
      wide = el.scrollWidth > el.clientWidth + 2;
    } catch (e) {
      wide = false;
    }
    if (el.classList) el.classList.toggle("is-wide", wide);
  });
}

// ★ 2026-12-09（用户实拍：模型"选哪个都变回默认"）：
//   未选中的行右侧是 `＋`（加），但点击处理把 `＋` 当成"移除"（只对已选行成立）
//   ⇒ 点＋等于空操作 ⇒ 用户以为选不上、chip 一直是「跟随默认」✗
//   把判定抽成纯函数，按"行是否已选"决定语义（可单测 ✓）
function chainPickAction(isOn, isRemoveSymbol) {
  if (isOn) return isRemoveSymbol ? "remove" : "none";
  return "add";          // 未选中的行：点哪儿（含＋）都等于加入 ✓
}
function chainRowHtml(ref, idx, lookup) {
  return (
    '<button type="button" class="chain-item is-on" data-ref="' + esc(ref) + '">' +
    '<span class="chain-no">' + (idx + 1) + "</span>" +
    '<span class="chain-nm">' + marqueeName(chainNameOf(ref, lookup)) + "</span>" +
    '<span class="chain-ord"><i data-up="1" title="上移（更优先）">↑</i>' +
    '<i data-down="1" title="下移">↓</i></span>' +
    '<span class="chain-x" title="从回退链移除">✕</span></button>'
  );
}
function chainListHtml(refs, models, kinds, lookup) {
  // 兼容旧的布尔调用（true=embedding / false=llm）；新代码一律传 kinds 数组
  const want = Array.isArray(kinds) ? kinds : (kinds ? ["embedding"] : ["llm"]);
  const known = new Set(models.map((m) => m.id));
  const orphan = refs
    .map((r, i) => (known.has(r) ? "" : chainRowHtml(r, i, lookup)))
    .join("");
  const rows = models
    .filter((m) => want.includes(m.kind))
    .slice()
    .sort((a, b) => String(a.provider || "").localeCompare(String(b.provider || ""), "zh"))
    .map((m) => {
      const i = refs.indexOf(m.id);
      return i >= 0
        ? chainRowHtml(m.id, i, lookup)
        : '<button type="button" class="chain-item" data-ref="' + esc(m.id) + '">' +
            '<span class="chain-no"></span><span class="chain-nm">' + marqueeName(modelLabel(m)) +
            '</span><span class="chain-ord"></span><span class="chain-x">＋</span></button>';
    })
    .join("");
  return orphan + rows;
}
// 原生单选：① 向量模型**不做回退链**（维度一致性 ⇒ 宁缺勿滥）② 回退链里那枚
// **隐藏**的 `<select data-key="*_model">` ⇒ 保证旧字段照样被收集，逻辑零改动 ✓
// ★ 2026-10-15（用户实拍）：空值状态原来只显示「使用 KiraAI 默认模型（未指定）」✗
//   完全看不出"跟随默认"到底是**哪个**模型 ✓（用户："别的向量字段写得好，这个括号很迷惑"）
//   现在与别的字段统一成：使用 KiraAI 默认{快速/主/向量}模型 ✓
function hostDefaultLabel(modelKey) {
  // ★ 2026-10-15：与其它字段**统一**的写法 ✓
  //   原来链栏是「使用 KiraAI 默认模型（未指定）」✗ —— 括号多余且让人误以为"没默认" ✓
  // ★ 2.22.23：JEV / 重排的空值**不是**"跟随宿主默认"，不能显示成"默认主模型" ✗
  if (modelKey && String(modelKey).indexOf("jev_") === 0) return "未选择（该组不使用）";
  if (modelKey === "rerank_model") return "不启用重排（使用内置排序）";
  const tip = modelKey === "embedding_model" ? "向量"
    : (modelKey === "compress_model" ? "快速" : "主");
  return "使用 KiraAI 默认" + tip + "模型";
}

function plainModelSelect(modelKey, value, models) {
  const isEmb = modelKey === "embedding_model";
  const kinds = kindsFor(modelKey);
  const tip = modelKey === "compress_model" ? "快速" : modelKey === "audit_model" ? "主" : "向量";
  return (
      // ★ 2026-10-14 用户实拍：这个**隐藏 select** 本来就要负责提交旧字段（*_model）✗
      //   但原来没给它 data-key ⇒ readConfig 收不到它 ⇒ 旧字段永远不被提交/不更新 ✗
      //   （而回退链的 input 又被通用渲染器覆盖成 data-key=*_model ✗ ⇒ 两者都错位 ✓）
      '<select class="' + (isEmb ? "" : "chain-hidden") + '" data-key="' + modelKey + '" data-kind="string">' +
    '<option value="">' + hostDefaultLabel(modelKey) + "</option>" +
    models
      .filter((m) => kinds.includes(m.kind))
      .slice()
      .sort((a, b) => String(a.provider || "").localeCompare(String(b.provider || ""), "zh"))
      .map((m) => {
        const legacy = Array.isArray(m.legacy) ? m.legacy : [];
        return (
          '<option value="' + esc(m.id) + '" ' +
          (value === m.id || legacy.includes(value) ? "selected" : "") + ">" +
          esc((m.name || m.model || m.id) + " · " +
              (m.provider || String(m.id).split(":")[0] || "") +
              kindTag(m.kind)) +
          "</option>"
        );
      })
      .join("") +
    (value && !models.some((m) => m.id === value || (Array.isArray(m.legacy) && m.legacy.includes(value)))
      ? '<option selected value="' + esc(value) + '">' + esc(value) + "（当前不可用）</option>"
      : "") +
    "</select>"
  );
}
function chainCombo(modelKey, value, models) {
  const chainKey = chainKeyOf(modelKey);
  const kinds = kindsFor(modelKey);
  const lookup = chainLookup(models);
  const refs = chainRefsOf(modelKey, value);
  return (
    '<div class="chain-combo" data-combo="' + chainKey + '" data-model-key="' + modelKey + '">' +
    '<input type="hidden" data-key="' + chainKey + '" data-field="' + chainKey +
    '" data-kind="array" value="' + esc(refs.join("\n")) + '">' +
    plainModelSelect(modelKey, refs[0] || "", models) +
    '<button type="button" class="chain-box">' +
    '<span class="chain-cnt">' + (refs.length ? refs.length + " 档" : "") + "</span>" +
    '<span class="chain-box-tx">' +
    marqueeName(refs.length ? chainNameOf(refs[0], lookup) : hostDefaultLabel(modelKey)) +
    '</span><span class="chain-caret">▾</span></button>' +
    '<div class="chain-menu hide">' +
    '<input type="search" class="chain-search" placeholder="搜索模型名 / 提供商…">' +
    '<div class="chain-list">' + chainListHtml(refs, models, kinds, lookup) + "</div>" +
    '<div class="chain-hint">点一下加入回退链 · ✕ 移除 · ↑↓ 调序 · 最多 10 档</div>' +
    "</div></div>"
  );
}
// ★ 2026-10-15（用户实拍："我 webui 注册的提供商和模型找不到"）：**列表只取一次** ✗
//   原来只有页面加载时 `models = (await api("/models"))?.models` ✓ ⇒ 之后你在 KiraAI WebUI 里
//   新建的提供商 / 新加的模型**永远进不了这个下拉** ✗（列表还按提供商名排序 ⇒ 看着像"到某家就结束"✗）
//   ⇒ 打开模型菜单时**重新拉一次**，并让界面上所有链控件就地重画 ✓（不动用户已选的内容 ✓）
async function refreshModels() {
  try {
    const d = await api("/models");
    const got = (d && d.models) || [];
    if (!got.length) return;
    models = got;
    $$("#configForm .chain-combo").forEach((c) => {
      // ★ 直接重画列表（**不能**靠 dispatch("input") ✗：链控件的监听器在"值没变"时会早退 ✗）
      const h = c.querySelector('input[type="hidden"]');
      const lst = c.querySelector(".chain-list");
      if (!h || !lst) return;
      const refs = (h.value || "").split("\n").map((s) => s.trim()).filter(Boolean);
      const kinds = kindsFor(c.dataset.modelKey);
      lst.innerHTML = chainListHtml(refs, models, kinds, chainLookup(models));
      markMarquees(c);                    // 新名字可能也长 ⇒ 重新判定滚动 ✓
    });
  } catch (e) { /* 网络抖动不影响已渲染的列表 ✓ */ }
}

function bindChainCombos() {
  $$("#configForm .chain-combo").forEach((combo) => {
    // ★ 2026-12-09：同一节点只绑一次 ✗
    //   若因任何原因重复绑定（例如未来某处再次调用而不重建 DOM），
    //   点击会先"加入"再"移除"⇒ 看起来点了没反应 ✓（这类 bug 极难查 ✓）
    if (combo.dataset.bound === "1") return;
    combo.dataset.bound = "1";
    const modelKey = combo.dataset.modelKey;
    const kinds = kindsFor(modelKey);
    const lookup = chainLookup(models);
    const hidden = combo.querySelector('input[type="hidden"]');
    const sel = combo.querySelector("select");
    const box = combo.querySelector(".chain-box");
    const menu = combo.querySelector(".chain-menu");
    const list = combo.querySelector(".chain-list");
    const search = combo.querySelector(".chain-search");
    let refs = (hidden.value || "").split("\n").map((s) => s.trim()).filter(Boolean).slice(0, (config && config.chain_max) || 10);
    // ★ 2026-10-12：链是**闭包内存态** ⇒ 外部（「恢复默认」等）改了隐藏值必须重新同步
    //   否则内存 refs 还是旧的，下一次 paint() 会把旧值写回隐藏框 ⇒ 用户看到"点了没反应"
    hidden.addEventListener("input", () => {
      const now = (hidden.value || "").split("\n").map((s) => s.trim()).filter(Boolean).slice(0, (config && config.chain_max) || 10);
      if (now.join("\n") === refs.join("\n")) return;   // paint() 自己触发的 ⇒ 早退（防死循环）
      refs = now;
      paint();
    });
    // ★ 2026-12-09：菜单打开时会 refreshModels() 换掉 models 全局 ✗
    //   而 lookup 是绑定时抓的快照 ⇒ 新模型的名字解析不到，显示成原始 id/旧值 ✓
    //   另外 select 的选项也是旧列表 ⇒ `sel.value = 新 ref` 失败 ⇒ 静默变成"默认" ✗
    //   ⇒ 见下面 paint()：现取 lookup，并确保选项存在 ✓
    const syncSelect = () => {
      const ref = refs[0] || "";
      if (!ref) {
        sel.value = "";
        return;
      }
      const exists = Array.prototype.some.call(
        sel.options || [], (o) => o.value === ref,
      );
      if (!exists) {
        const opt = document.createElement("option");
        opt.value = ref;
        opt.textContent = chainNameOf(ref, chainLookup(models));
        sel.appendChild(opt);
      }
      sel.value = ref;
    };
    const paint = () => {
      hidden.value = refs.join("\n");
      syncSelect();
      const boxTx = combo.querySelector(".chain-box-tx");
      const cntEl = combo.querySelector(".chain-cnt");
      if (!boxTx || !cntEl) return;            // 结构已被重渲染 ⇒ 直接跳过（不抛 ✓）
      boxTx.innerHTML =
        marqueeName(refs.length
          ? chainNameOf(refs[0], chainLookup(models))
          : hostDefaultLabel(modelKey));
      cntEl.textContent = refs.length ? refs.length + " 档" : "";
      list.innerHTML = chainListHtml(refs, models, kinds, chainLookup(models));
      markMarquees(combo);        // ★ 名字长到放不下 ⇒ 打标 is-wide（CSS 才会滚 ✓）
      hidden.dispatchEvent(new Event("input", { bubbles: true }));
    };
    const move = (ref, d) => {
      const i = refs.indexOf(ref), j = i + d;
      if (i < 0 || j < 0 || j >= refs.length) return;
      const t = refs[i]; refs[i] = refs[j]; refs[j] = t;
    };
    list.addEventListener("click", (e) => {
      const row = e.target.closest(".chain-item");
      if (!row) return;
      const ref = row.dataset.ref;
      if (e.target.dataset.up) return move(ref, -1), paint();
      if (e.target.dataset.down) return move(ref, 1), paint();
      const act = chainPickAction(
        row.classList.contains("is-on"),
        e.target.classList.contains("chain-x"),
      );
      if (act === "none") return;                           // 已选行本体：只有 ✕ 才移除 ✓
      if (act === "remove") {
        refs = refs.filter((r) => r !== ref);
        return paint();
      }
      if (refs.length >= 10) return toast("回退链最多 10 档 ✓");
      refs.push(ref);
      paint();
    });
    search.addEventListener("input", () => {
      const q = search.value.trim().toLowerCase();
      list.querySelectorAll(".chain-item").forEach((row) => {
        row.classList.toggle("hide", !!q && !row.textContent.toLowerCase().includes(q));
      });
    });
    box.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = !menu.classList.contains("hide");
      $$("#configForm .chain-menu").forEach((m) => m.classList.add("hide"));
      $$("#configForm .chain-box").forEach((b) => b.classList.remove("is-open"));
      if (!open) {
        refreshModels();          // ★ 打开菜单就重新拉一次模型列表（WebUI 新加的提供商/模型立刻可见 ✓）
        menu.classList.remove("hide");
        // ★ 2026-10-15（用户实拍"列表滚不了"）：**展开之后必须重新测量** ✗
        //   列表渲染时菜单是隐藏的 ⇒ scrollWidth/clientWidth 都是 0 ✗
        //   ⇒ 永远标不上 is-wide ⇒ 之后悬停也不滚 ✓（这就是真原因 ✓）
        markMarquees(combo);
        box.classList.add("is-open");
        search.value = "";
        search.dispatchEvent(new Event("input"));
        search.focus();
      }
    });
    menu.addEventListener("click", (e) => e.stopPropagation());
  });
  document.addEventListener("click", () => {
    $$("#configForm .chain-menu").forEach((m) => m.classList.add("hide"));
    $$("#configForm .chain-box").forEach((b) => b.classList.remove("is-open"));
  });
}
// ★ 2026-10-10（用户反馈"设置里找不到"）：131 项平铺 ⇒ 加**搜索** + **常用置顶**
// ★ 2026-10-11（用户反馈）：**不要拍脑袋写"常用"** ✗，也**不要挪动设置的原有位置** ✗
//   ⇒ 改为**记录用户真实搜索过的东西**（localStorage ✓ 只记用户自己敲过的关键词 ✓）
//      没搜过就只显示一句中性提示 ✓
const RECENT_SEARCH_KEY = "memoryz.recentSearch";
function recentSearches() {
  try {
    const raw = JSON.parse(localStorage.getItem(RECENT_SEARCH_KEY) || "[]");
    return Array.isArray(raw) ? raw.filter((x) => typeof x === "string" && x).slice(0, 6) : [];
  } catch (e) {
    return [];
  }
}
function rememberSearch(q) {
  const key = String(q || "").trim();
  if (!key) return;
  const list = recentSearches().filter((x) => x !== key);
  list.unshift(key);
  try {
    localStorage.setItem(RECENT_SEARCH_KEY, JSON.stringify(list.slice(0, 6)));
  } catch (e) {
    /* 隐私模式/配额满 ⇒ 忽略 ✓ 不影响搜索本身 ✓ */
  }
}
function setupConfigTools() {
  const form = $("#configForm"), search = $("#cfgSearch"), count = $("#cfgCount"), head = $("#cfgHead");
  if (!form || !search) return;
  const fields = () => $$("#configForm .field");
  let timer = null;
  const paintRecent = () => {
    if (!head) return;
    const list = recentSearches();
    head.innerHTML = list.length
      ? "最近搜索：" +
        list
          .map((k) => '<button type="button" class="cfg-recent" data-q="' + esc(k) + '">' + esc(k) + "</button>")
          .join("")
      : "输入关键词即可筛选（例如「自我」「JEV」「压缩」）· 搜过的词会记在这里 ✓";
    head.querySelectorAll(".cfg-recent").forEach((b) => {
      b.onclick = () => {
        search.value = b.dataset.q;
        search.dispatchEvent(new Event("input"));
        search.focus();
      };
    });
  };
  const update = () => {
    const q = search.value.trim().toLowerCase();
    let shown = 0;
    fields().forEach((el) => {
      const k = el.dataset.field || "";
      const name = (el.querySelector("span")?.textContent || "").toLowerCase();
      const hit = !q || k.toLowerCase().includes(q) || name.includes(q) || el.textContent.toLowerCase().includes(q);
      el.classList.toggle("hide", !hit);
      if (hit) shown += 1;
    });
    if (count) count.textContent = q ? shown + " / " + fields().length + " 项" : "共 " + fields().length + " 项设置";
    // ★ 只有"用户真的搜出了结果"才记一笔 ✓（避免把半截输入也记下来 ✗）
    if (q && shown > 0) {
      clearTimeout(timer);
      timer = setTimeout(() => {
        rememberSearch(search.value.trim());
        paintRecent();
      }, 900);
    }
  };
  search.oninput = update;                                 // 幂等：每次渲染后重绑即可 ✓
  paintRecent();
  update();
}
function renderConfig(values) {
  $("#configForm").innerHTML = Object.entries(config.schema.properties)
    .map(([key, p]) => {
      // ★ 2026-10-10（用户要求 v2）：回退链**不单独占一格** ✓
      //   它的值由 `*_model` 那个字段里的「下拉内编辑」控件带着 ⇒ 这里不渲染 ✓
      if (key.endsWith("_models")) return "";
      const type = p.type,
        value = values[key];
      let input = "";
      if (type === "boolean")
        input = '<input type="checkbox" ' + (value ? "checked" : "") + ">";
      else if (key.endsWith("_model"))
        // ★ 2026-10-10（用户要求 v2）：**就在选默认模型的地方**编回退链 ✓
        //   向量模型**不做回退链**（维度一致性 ⇒ 宁缺勿滥）⇒ 保持原生单选 ✓
        input = key === "embedding_model"
          ? plainModelSelect(key, value, models)
          : chainCombo(key, value, models);
      else if (p.enum)
        input =
          "<select>" +
          p.enum
            .map(
              (v) =>
                '<option value="' +
                esc(v) +
                '" ' +
                (value === v ? "selected" : "") +
                ">" +
                esc(
                  {
                    global: "全局 · 跨用户跨会话",
                    linked: "同参与者 · 关联会话",
                    session: "当前会话",
                    allow: "允许 · 其他会话放普通事实块",
                    filter: "仅当前会话 · 过滤其他会话",
                    lift: "允许 · 跨会话也放进常识块",
                  }[v] || v,
                ) +
                "</option>",
            )
            .join("") +
          "</select>";
      else if (
        type === "array" ||
        key === "compress_instruction" ||
        key.endsWith("_prompt") || key.endsWith("_prompt_append")
      )
        input =
          "<textarea>" +
          esc(Array.isArray(value) ? value.join("\n") : value) +
          "</textarea>";
      else
        input =
          '<input type="' +
          (["number", "integer"].includes(type) ? "number" : "text") +
          '" value="' +
          esc(value) +
          '" ' +
          (p.minimum !== undefined ? 'min="' + p.minimum + '"' : "") +
          " " +
          (p.maximum !== undefined ? 'max="' + p.maximum + '"' : "") +
          ' step="' +
          (type === "number" ? "any" : "1") +
          '">';
      // ★ 2026-10-14（用户实拍严重问题）：模型字段的 HTML 其实是**整条回退链控件** ✗
      //   下面这条 replace 命中的是控件里的**第一个 input**（= 链的权威输入 ✗）
      //   ⇒ 把它的 `data-key=<*_models>` / `data-kind=array` **覆盖成**旧字段名与 string ✗
      //   ⇒ `readConfig` 于是把链当成旧字符串字段提交 ⇒ **权威的链从没被提交** ✗
      //     ⇒ 保存成功、切页回来还是旧模型（用户报的就是这个 ✓）
      //   链控件自己已经带对了属性 ⇒ 对它**跳过**这条替换 ✓
      if (!(key.endsWith("_model") && key !== "embedding_model")) {
      input = input.replace(
        /<(input|select|textarea)/,
        '<$1 data-key="' + key + '" data-kind="' + type + '"',
      );
      }
      const wide =
      key === "compress_instruction" || key.endsWith("_prompt") || key.endsWith("_prompt_append");
      const restorable =
        p.default !== undefined &&
        (wide || type === "array" || type === "string" || type === "markdown");
      // ★ 2026-12-09（用户实拍：选完模型又变回"跟随默认"）：
      //   原来外层是 <label class="field">，而「恢复默认」按钮是它里面**第一个可标注控件**
      //   ⇒ 按 HTML 规范，点击 label 上的非控件区域（菜单留白/帮助文字/字段标题）
      //     会触发 label 激活 = 等价于点了「恢复默认」✗ ⇒ 每点一下就清空一次 ✗
      //   改为 <div>：不再有 label 激活语义（样式只依赖 .field 类 ✓ 无副作用 ✓）
      return (
        '<div class="field ' +
        (wide ? "wide" : "") +
        '" data-field="' + esc(key) +
        '"><span>' +
        esc(config.labels?.[key] || fields[key] || key) +
        (restorable
          ? '<button type="button" class="restore" data-default="' + key + '">恢复默认</button>'
          : "") +
        "</span>" +
        input +
        "<small>" +
        esc(config.help?.[key] || "") +
        "</small></div>"
      );
    })
    .join("");
  // ★ 2026-10-10：模型回退链的标签编辑器接线（有序 ✓ 可调序 ✓ 可删 ✓）
  // ★ 2026-10-10（用户要求 v2）：下拉内编辑控件接线 + 设置搜索 ✓
  bindChainCombos();
  markMarquees(document);      // ★ 初次渲染也判定一次（否则要等点一下才滚 ✓）
  setupConfigTools();
  applyBatchMode();   // v2.18.15：按当前模式收起另一套参数 ✓
  $$("#configForm [data-key]").forEach(
    (e) =>
      (e.oninput = () => {
        vectorControls();
        applyBatchMode();   // 切换模式时立刻收/放 ✓ 不用刷新 ✓
        configDirty = true;
        $("#dirty").textContent = "有未保存的修改";
        saveDraft();
      }),
  );
  // ★ 2026-12-09（用户实拍：设置里选完模型又变回"跟随默认"）：
  //   字段外层是 <label class="field">，而「恢复默认」按钮是它里面**第一个可标注控件** ✗
  //   ⇒ 浏览器会把 label 上的**非控件点击**当成"点击该控件"（菜单留白、帮助文字、
  //     字段标题都算）⇒ 每点一下就把这条链路清空一次（提示"已恢复默认"）✗
  //   ⇒ 表现就是"选任何模型都还是跟随默认"✓
  //   这里只拦**非控件**点击的默认行为（真控件/按钮照常工作）✓
  $$("#configForm .field").forEach((field) => {
    if (!field.querySelector("button.restore")) return;   // 没有「恢复默认」的字段无此问题
    field.addEventListener(
      "click",
      (event) => {
        const target = event.target;
        if (!target || !target.closest) return;
        if (target.closest("input, select, textarea, button, a")) return;
        event.preventDefault();          // 不让 label 去"点"恢复默认
      },
      true,                              // 捕获阶段：要早于 label 的激活行为
    );
  });
  $$("#configForm [data-default]").forEach(
    (b) =>
      (b.onclick = (event) => {
        event.preventDefault();
        const key = b.dataset.default;
        const sm = (config.schema.properties || {})[key] || {};
        // ★ 2026-10-12（用户实拍）：**不能只读 schema.properties[key].default**
        //   `*_models` 是 default_factory=list ⇒ JSON Schema 里根本没有 default
        //   ⇒ 旧代码读到 undefined 就 return ⇒ 点「恢复默认」毫无反应（用户报的正是这个）
        //   现在：① 后端 /config 给的 defaults 全表优先  ② 退到 schema.default
        //        ③ 最后按类型给"清空/关掉"的语义默认（绝不再静默 return）
        let fallback;
        if (config.defaults && Object.prototype.hasOwnProperty.call(config.defaults, key)) {
          fallback = config.defaults[key];
        } else if (sm.default !== undefined) {
          fallback = sm.default;
        } else {
          fallback = sm.type === "boolean" ? false
            : sm.type === "integer" || sm.type === "number" ? 0 : "";
        }
        // ★ 成对清空（2026-10-14 用户实拍：只清链 ⇒ 旧字段把旧模型**复活** ✗）：
        //   链 `*_models` 与它的旧单模型 `*_model` / `*_model_name` **一起**恢复 ✓
        const keys = restoreKeysOf(key);
        const shown = [];
        keys.forEach((k) => {
          const ksm = (config.schema.properties || {})[k] || {};
          let val;
          if (config.defaults && Object.prototype.hasOwnProperty.call(config.defaults, k)) {
            val = config.defaults[k];
          } else if (ksm.default !== undefined) {
            val = ksm.default;
          } else {
            val = ksm.type === "boolean" ? false
              : (ksm.type === "integer" || ksm.type === "number") ? 0 : "";
          }
          // ★ 2026-12-09（用户问"恢复默认按钮本身还好用吗"时实测发现）：
          //   旧写法把两个选择器**合成一个** querySelector ✗
          //   `#configForm [data-field=...]` 会先命中**字段容器**（.field 自己就带 data-field）
          //   ⇒ 把值写到了 div 上（无效）⇒ 文本/提示词字段点「恢复默认」只弹提示、内容没变 ✗
          //   （模型字段"看起来生效"只是因为成对清空了 *_models ⇒ 链跟着变空 ✓）
          //   ⇒ 先按 data-key 找真正的控件；退路也只认 input/select/textarea ✓
          const elx =
            document.querySelector('#configForm [data-key="' + k + '"]') ||
            document.querySelector(
              '#configForm input[data-field="' + k + '"],' +
              '#configForm select[data-field="' + k + '"],' +
              '#configForm textarea[data-field="' + k + '"]',
            );
          if (!elx) return;
          if (Array.isArray(val)) elx.value = val.join("\n");
          else if (elx.type === "checkbox") elx.checked = !!val;
          else elx.value = val;
          elx.dispatchEvent(new Event("input", { bubbles: true }));
          if (elx.tagName === "SELECT") elx.dispatchEvent(new Event("change", { bubbles: true }));
          shown.push(k + "=" + (Array.isArray(val)
            ? (val.length ? val.join(" → ") : "跟随默认")
            : (val === "" ? "跟随默认" : String(val))));
        });
        // 链编辑器按新值重新同步 ✓（外部改了隐藏值 ⇒ 闭包状态与显示都要跟着变 ✓）
        // ★ 2026-12-09：原来派发在 `.chain-combo`（外层容器）上 ✗
        //   input 事件只向上冒泡 ⇒ 监听器挂在子节点 hidden input 上，**永远收不到** ✗
        //   ⇒ 闭包 refs 仍是旧值 ⇒ 之后任一交互都会把旧链写回去（"恢复默认又变回来了"✓）
        document.querySelectorAll('#configForm .chain-combo input[type="hidden"]').forEach((h) => {
          h.dispatchEvent(new Event("input", { bubbles: true }));
        });
        toast("已恢复默认（" + shown.join(" ｜ ") + "）—— 记得点「保存并生效」");
      }),
  );
  vectorControls();
}
async function guard(fn) {
  try {
    $("#error").classList.add("hide");
    await fn();
  } catch (e) {
    fail(e);
  }
}
$("#retryMigration").onclick = () =>
  guard(async () => {
    const b = $("#retryMigration");
    b.disabled = true;
    try {
      await api("/migrate", {});
      await poll();
      toast("迁移检查完成，请查看报告");
    } finally {
      b.disabled = false;
    }
  });
$$("[data-tab]").forEach(
  (e) =>
    (e.onclick = () =>
      guard(async () => {
        await selectTab(e.dataset.tab);
        if (e.dataset.tab === "health") {
          // ★ 2026-09-19 二改（用户实测"不切页就永远正在加载"）：
          //   ⚠️ 重试必须放 **finally** —— 原来写在 `await loadHealth()` **后面** ✗
          //      它一旦抛错/卡住，那行代码根本不会执行 ✗（"补救放在失败路径之后"）
          const heal = (tries) => {
            const m = $("#healthMeta");
            if (!m) return;
            if (!/正在加载/.test(m.textContent)) return;      // 已经出内容 ✓ 收工
            if (tries <= 0) {
              m.textContent = "加载失败：点右上「自动刷新」可重试 ✓";
              return;
            }
            loadHealth(healthPage)
              .catch(() => {})
              .finally(() => setTimeout(() => heal(tries - 1), 1200));
          };
          try {
            await loadHealth();
          } catch (err) {
            /* 抛错也照样排期自愈 ✓ */
          } finally {
            setTimeout(() => heal(3), 1200);
          }
        }
      })),
);
$("#refresh").onclick = () =>
  guard(async () => {
    await refreshNow();
    autoRefresh = !autoRefresh;
    localStorage.setItem("alife-auto-refresh", autoRefresh ? "on" : "off");
    applyRefreshMode();
  });
async function refreshNow() {
  await poll();
  if (tab === "archives") await loadArchives();
  if (tab === "profiles") await loadFacts();
  if (tab === "names") await loadNames();
}
function applyRefreshMode() {
  const button = $("#refresh");
  button.classList.toggle("auto", autoRefresh);
  button.setAttribute("aria-pressed", String(autoRefresh));
  $("#refreshLabel").textContent = autoRefresh ? "自动刷新" : "手动刷新";
  button.title = autoRefresh
    ? "自动刷新中 · 点击切换为手动"
    : "手动刷新 · 点击刷新并恢复自动";
  if (refreshTimer) clearInterval(refreshTimer);
  refreshTimer = autoRefresh
    ? setInterval(() => {
        if (!document.hidden) poll();
      }, 2500)
    : null;
}
// ---- 主题：用户选过就要守住，别被宿主的桥脚本改回去 ----
// 宿主把插件页放在 iframe 里，并自动注入 /plugin-bridge.js；那个桥会按**宿主的**主题
// 反复设置 <html data-theme>（切侧边栏、宿主主题变化都会触发）→ 用户的选择会被瞬间覆盖 ✗
const THEME_KEY = "alife-theme";

function savedTheme() {
  try {
    const value = localStorage.getItem(THEME_KEY);
    return value === "dark" || value === "light" ? value : "";
  } catch (err) {
    return "";
  }
}
function syncThemeButton(theme) {
  const button = $("#theme");
  if (!button) return;
  button.textContent = theme === "dark" ? "☾" : "☀";
  const saved = savedTheme();
  button.title = saved
    ? theme === "dark"
      ? "当前：黑夜主题（点击切到明亮）"
      : "当前：明亮主题（点击切到黑夜）"
    : "当前跟随宿主主题（点击可固定为" + (theme === "dark" ? "明亮" : "黑夜") + "）";
  button.setAttribute("aria-label", button.title);
}
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  syncThemeButton(theme);
}
function initTheme() {
  // 内联脚本已经设过一次（避免首帧闪）；这里兜底 + 同步按钮图标
  applyTheme(savedTheme() || document.documentElement.dataset.theme || "light");
  // 宿主桥改 data-theme 时：用户明确选过 → 抢回来；没选过 → 跟随宿主，只同步图标
  new MutationObserver(() => {
    const saved = savedTheme();
    const current = document.documentElement.dataset.theme;
    if (saved) {
      if (current !== saved) applyTheme(saved);
    } else {
      syncThemeButton(current === "dark" ? "dark" : "light");
    }
  }).observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["data-theme"],
  });
}
$("#theme").onclick = () => {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  applyTheme(next);
  try {
    localStorage.setItem(THEME_KEY, next);
  } catch (err) {
    /* 记不住就只在本次会话生效 */
  }
};
let forceMotion = localStorage.getItem("alife-motion") === "force";
function applyMotion() {
  if (forceMotion) document.documentElement.dataset.motion = "force";
  else delete document.documentElement.dataset.motion;
  const button = $("#motion");
  button.setAttribute("aria-pressed", String(forceMotion));
  button.classList.toggle("on", forceMotion);
  button.title = forceMotion
    ? "动效已强制开启 · 点击跟随系统"
    : "动效跟随系统 · 点击强制开启";
}
$("#motion").onclick = () => {
  forceMotion = !forceMotion;
  localStorage.setItem("alife-motion", forceMotion ? "force" : "auto");
  applyMotion();
};
applyMotion();
/* ---- 星尘与流星：背景一层、前景一层，同色系随机变色 ---- */
const FX_HUES = [240, 252, 262, 272, 282, 294, 306];
let fxEnabled = localStorage.getItem("alife-fx") !== "off";
let fxTimers = [];
const fxReduce = window.matchMedia("(prefers-reduced-motion: reduce)");
const fxAllowed = () =>
  fxEnabled && !(fxReduce.matches && !forceMotion);
function buildStars() {
  const layer = $("#fxStars");
  if (!layer) return;
  layer.innerHTML = "";
  const count = window.innerWidth < 720 ? 36 : 72;
  for (let i = 0; i < count; i += 1) {
    const star = document.createElement("i");
    const size = 1 + Math.random() * 1.9;
    star.style.cssText =
      "left:" + (Math.random() * 100).toFixed(2) + "%;" +
      "top:" + (Math.random() * 100).toFixed(2) + "%;" +
      "width:" + size.toFixed(2) + "px;height:" + size.toFixed(2) + "px;" +
      "--fx-hue:" + FX_HUES[Math.floor(Math.random() * FX_HUES.length)] + ";" +
      "--fx-dur:" + (2.2 + Math.random() * 4.6).toFixed(2) + "s;" +
      "--fx-delay:" + (-Math.random() * 7).toFixed(2) + "s;";
    layer.appendChild(star);
  }
}
function spawnMeteor(front) {
  const layer = front ? $("#fxFront") : $("#fxStars");
  if (!layer) return;
  const hue = FX_HUES[Math.floor(Math.random() * FX_HUES.length)];
  // 方向：0°=向右、90°=正下、180°=向左 —— 取 0~180 就永远不会向上飞
  const angle = 8 + Math.random() * 164;
  const rad = (angle * Math.PI) / 180;
  const distance = front ? 70 + Math.random() * 45 : 55 + Math.random() * 45;
  const travelX = Math.cos(rad) * distance;
  const travelY = Math.sin(rad) * distance * 0.6;
  // 起点随方向换边：向右飞从左侧入场、向左飞从右侧入场，纵向都偏上
  const fromLeft = Math.cos(rad) >= 0;
  const node = document.createElement("div");
  node.className = "meteor";
  node.style.cssText =
    "left:" + (fromLeft ? -18 + Math.random() * 44 : 56 + Math.random() * 44).toFixed(1) + "vw;" +
    "top:" + (-16 + Math.random() * 36).toFixed(1) + "vh;" +
    "--fx-hue:" + hue + ";" +
    "--fx-angle:" + angle.toFixed(1) + "deg;" +
    "--fx-dx:" + travelX.toFixed(1) + "vw;" +
    "--fx-dy:" + travelY.toFixed(1) + "vh;" +
    "--fx-len:" +
    (front ? 150 + Math.random() * 110 : 80 + Math.random() * 90).toFixed(0) +
    "px;--fx-thick:" + (front ? 3 : 2) + "px;" +
    "--fx-fly:" +
    (front ? 1.05 + Math.random() * 0.75 : 1.35 + Math.random() * 1.1).toFixed(2) +
    "s;";
  node.innerHTML = "<span></span>";
  node.addEventListener("animationend", () => node.remove());
  layer.appendChild(node);
}
function fxLoop(front, min, max) {
  const tick = () => {
    fxTimers.push(
      setTimeout(() => {
        if (fxAllowed() && !document.hidden) spawnMeteor(front);
        tick();
      }, (min + Math.random() * (max - min)) * 1000),
    );
  };
  tick();
}
function applyFx() {
  document.documentElement.dataset.fx = fxEnabled ? "on" : "off";
  const button = $("#fx");
  if (button) {
    button.setAttribute("aria-pressed", String(fxEnabled));
    button.classList.toggle("on", fxEnabled);
    button.title = fxEnabled
      ? "星尘与流星：开 · 点击关闭"
      : "星尘与流星：关 · 点击开启";
  }
  fxTimers.forEach(clearTimeout);
  fxTimers = [];
  const back = $("#fxStars"),
    front = $("#fxFront");
  if (fxAllowed()) {
    buildStars();
    fxLoop(false, 5, 12); // 背景流星
    fxLoop(true, 14, 30); // 前景流星：偶尔从卡片上掠过
  } else {
    if (back) back.innerHTML = "";
    if (front) front.innerHTML = "";
  }
}
$("#fx").onclick = () => {
  fxEnabled = !fxEnabled;
  localStorage.setItem("alife-fx", fxEnabled ? "on" : "off");
  applyFx();
};
document.addEventListener("visibilitychange", () =>
  document.documentElement.toggleAttribute("data-fx-paused", document.hidden),
);
window.addEventListener("resize", () => {
  if (fxAllowed()) buildStars();
});
applyFx();
initTheme();
const BOOT_QUOTES = [
  "和谁的记忆，我都不想忘记",
  "每段记忆，都有来处",
  "和你的记忆，我不想再忘记",
  "想念，念想",
  "记得，是最长情的陪伴",
  "把时间，收进可以回去的地方",
  "走过的路，都在这里",
  "你忘掉的，我替你记着",
  "往事有光，来日有信",
  "每一次相遇，都值得被留存",
  "我们把日子，过成了故事",
  "记忆不是负担，是归处",
];
let bootConfig = { enabled: true, replay_seconds: 90 };
try {
  Object.assign(bootConfig, JSON.parse(localStorage.getItem("alife-boot") || "{}"));
} catch {}
let bootPlaying = true,
  bootTimer = null,
  bootHiddenAt = 0;
function bootQuote() {
  const quote = $("#bootQuote");
  if (!quote) return;
  const text = BOOT_QUOTES[Math.floor(Math.random() * BOOT_QUOTES.length)];
  quote.replaceChildren(
    ...[...text].map((ch, index) => {
      const span = document.createElement("span");
      span.textContent = ch;
      span.style.setProperty("--i", index);
      return span;
    }),
  );
}
function endBoot() {
  const boot = $("#boot");
  if (!boot || !bootPlaying) return;
  boot.classList.add("skip");
  clearTimeout(bootTimer);
  bootTimer = setTimeout(() => {
    boot.hidden = true;
    boot.classList.remove("skip");
    bootPlaying = false;
  }, 320);
}
function startBootTimer() {
  clearTimeout(bootTimer);
  bootTimer = setTimeout(endBoot, 3900);
}
function playBoot(replay) {
  const boot = $("#boot");
  if (!boot) return;
  if (!bootConfig.enabled) {
    boot.hidden = true;
    return;
  }
  if (replay) {
    if (bootPlaying) return;
    // Replacing the node restarts every CSS animation, including pseudo-elements.
    const fresh = boot.cloneNode(true);
    boot.replaceWith(fresh);
  }
  const current = $("#boot");
  current.hidden = false;
  current.classList.remove("skip");
  bootPlaying = true;
  bootQuote();
  startBootTimer();
}
// The static markup is already animating; just fill the quote and arm the timer.
playBoot(false);
document.addEventListener("click", (event) => {
  if (bootPlaying && event.target.closest("#boot")) endBoot();
});
document.addEventListener("keydown", (event) => {
  if (bootPlaying && ["Escape", "Enter", " "].includes(event.key)) endBoot();
});
function bootReplay() {
  if (!bootHiddenAt) return;
  const gap = (Date.now() - bootHiddenAt) / 1000;
  bootHiddenAt = 0;
  const cooldown = Number(bootConfig.replay_seconds);
  if (cooldown > 0 && gap >= cooldown) playBoot(true);
}
new IntersectionObserver(
  (entries) => {
    for (const entry of entries) {
      if (entry.isIntersecting) bootReplay();
      else if (!bootHiddenAt) bootHiddenAt = Date.now();
    }
  },
  { threshold: 0 },
).observe(document.documentElement);
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") bootReplay();
  else if (!bootHiddenAt) bootHiddenAt = Date.now();
});
$("#new").onclick = newMemory;
$("#closeEditor").onclick = () => {
  $("#editor").close();
  saveDraft();
};
$("#editText").oninput = saveDraft;
$("#search").onclick = () =>
  guard(() => {
    offset = 0;
    return loadArchives();
  });
$("#keyword").onkeydown = (e) => {
  if (e.key === "Enter") $("#search").click();
};
for (const id of ["#session", "#level", "#includeGlobal"])
  $(id).onchange = () =>
    guard(() => {
      offset = 0;
      return loadArchives();
    });
$("#factContent").onchange = () =>
  guard(() => {
    factOffset = 0;
    $("#subject").placeholder = $("#factContent").checked
      ? "搜索事实内容，比如「猫粮」「加班」"
      : "按实体 ID 筛选画像";
    clearGraphFocus();
    return loadFacts();
  });
$("#category").onchange = () =>
  guard(() => {
    factOffset = 0;
    clearGraphFocus();
    return loadFacts();
  });
$("#subject").onkeydown = (e) => {
  if (e.key === "Enter") $("#filterFacts").click();
};
$("#nameQuery").onkeydown = (e) => {
  if (e.key === "Enter") $("#searchNames").click();
};
$("#prev").onclick = () =>
  guard(() => {
    offset = Math.max(0, offset - 20);
    return loadArchives();
  });
$("#next").onclick = () =>
  guard(() => {
    offset += 20;
    return loadArchives();
  });
$("#filterFacts").onclick = () =>
  guard(() => {
    factOffset = 0;
    clearGraphFocus();
    return loadFacts();
  });
$("#factPrev").onclick = () =>
  guard(() => {
    factOffset = Math.max(0, factOffset - 100);
    return loadFacts();
  });
$("#factNext").onclick = () =>
  guard(() => {
    factOffset += 100;
    return loadFacts();
  });
$("#saveEdit").onclick = () =>
  guard(async () => {
    const b = $("#saveEdit");
    b.disabled = true;
    try {
      await saveEdit();
    } finally {
      b.disabled = false;
    }
  });
$("#forget").onclick = () =>
  // 编辑器已关（current=null）时点它会崩 ⇒ 先守卫；不能把 undefined 当 false ✗
  guard(() => {
    if (!current || !current.row) return;
    // 锁定的条目：人仍可移出，但先确认一次（锁只挡自动整理与模型 ✓）
    if (current.row.locked && current.row.active &&
        !confirm("这条永久记忆已锁定（后台整理和模型都不会移出它）。\n确定要手动移出吗？")
    ) return;
    return saveEdit({ active: !current.row.active });
  });
$("#delete").onclick = () => $("#deleteConfirm").classList.remove("hide");
$("#cancelDelete").onclick = () => $("#deleteConfirm").classList.add("hide");
$("#confirmDelete").onclick = () =>
  guard(async () => {
    const b = $("#confirmDelete");
    b.disabled = true;
    try {
      await saveEdit({ deleted: true });
    } finally {
      b.disabled = false;
    }
  });
async function saveConfigNow() {
  const result = await api("/config", {
    revision: config.revision,
    settings: readConfig(),
  });
  config.revision = result.revision;
  config.settings = readConfig();
  configDirty = false;
  $("#conflict").classList.add("hide");
  $("#dirty").textContent = "已保存，配置立即生效";
  saveDraft();
  toast("配置已生效");
}

$("#saveConfig").onclick = () =>
  guard(async () => {
    try {
      await saveConfigNow();
    } catch (e) {
      // v2.18.12：版本冲突**不当错误弹窗** ✓ 改为常驻条 + 两条真正可行的出路 ✓
      // （旧文案让人"重新打开最新版本再保存" ✗ 但刷新后草稿会带回旧版本号 →
      //   再点保存**仍然冲突** ✗ 是一句错误指引 ✓）
      if (e.status !== 409) {
        // ★ 2026-09-29：非 409 失败以前只弹 toast ✗ ⇒ 状态条还留着上一次的
        //   「已保存，配置立即生效」✗（用户会以为这次也存上了 ✗）⇒ 写明失败态 ✓
        $("#dirty").textContent = "保存失败：未生效";
        throw e;
      }
      $("#conflict").classList.remove("hide");
      $("#dirty").textContent = "未保存：设置已在别处被改过";
    }
  });

// 出路一：用我的修改覆盖 —— 只借服务端**最新**的 revision ✓ 表单内容仍是你的 ✓
$("#conflictOverwrite").onclick = () =>
  guard(async () => {
    const fresh = await api("/config");
    config.revision = fresh.revision;
    await saveConfigNow();
  });

// 出路二：丢弃我的修改，载入最新（loadConfig 会重拉、重渲染并清掉草稿 ✓）
$("#conflictDiscard").onclick = () =>
  guard(async () => {
    await loadConfig();
    $("#conflict").classList.add("hide");
    toast("已载入最新设置");
  });
// v2.18.19：整理永久记忆时先问一句 —— 按冷却 还是 全部重新整理 ✓
// 用仓库既有的原生 `<dialog class="dialog">` ✓（已有样式与 ::backdrop ✓ 自带 ESC 关闭 ✓）
function askTidyMode() {
  return new Promise((resolve) => {
    // 冷却天数从设置表单读 ✓（没渲染就读不到 → 回退 14 ✓）
    const box = document.querySelector('[data-key="permanent_tidy_days"]');
    const days = (box && box.value) || "14";
    const d = document.createElement("dialog");
    d.className = "dialog";
    // v2.18.23：按仓库**房型风格**重写 ✓（panel-title + muted + notice + actions + primary ✓）
    // 两个选项做成"可选卡片" ✓（.tidy-opt ✓ 样式只吃主题变量 ⇒ 深浅色自动适配 ✓）
    d.innerHTML =
      '<div class="panel-title"><h2>整理永久记忆</h2>' +
      '<button id="tidyClose" aria-label="关闭">×</button></div>' +
      '<p class="muted">永久记忆会常驻在会话上下文里，整理会重新核对它们与原文的关系。</p>' +
      '<div class="notice">按冷却整理更省 token；全部重新整理更彻底。</div>' +
      '<label class="field tidy-opt"><input type="radio" name="tidymode" value="due" checked>' +
      '<span><b>只整理到期的</b>' +
      '<small class="muted">按 ' + days + ' 天冷却，挑还没整理过的会话；token 花得更少</small></span></label>' +
      '<label class="field tidy-opt"><input type="radio" name="tidymode" value="all">' +
      '<span><b>全部重新整理</b>' +
      '<small class="muted">无视冷却，把每个会话常驻的永久记忆都过一遍；' +
      'token 花得更多，但会重新提取事实</small></span></label>' +
      // ★ 2026-09-19（用户要求）：全局**不做**"完全重新提取"（会连本来好好的事实一起重写），
      //   这里只给一句指引小字 ✓
      '<p class="muted">如果有你认为没有提取到位、想重复自动提取的，' +
      '可在永久记忆页面对单条强制重新提取事实。</p>' +
      '<div class="actions"><button id="tidyCancel">取消</button>' +
      '<button id="tidyGo" class="primary">开始</button></div>';
    document.body.appendChild(d);
    const done = (v) => { try { d.close(); } catch (err) {} d.remove(); resolve(v); };
    d.querySelector("#tidyCancel").onclick = () => done(null);
    d.querySelector("#tidyClose").onclick = () => done(null);
    d.querySelector("#tidyGo").onclick = () =>
      done(d.querySelector('input[name="tidymode"]:checked')?.value || "");
    // 选中项高亮 ✓（JS 切 class ✗ 不依赖 :has ✓ 兼容性更稳 ✓）
    const mark = () => d.querySelectorAll(".tidy-opt").forEach((el) => {
      const input = el.querySelector("input");
      el.classList.toggle("on", !!(input && input.checked));
    });
    d.querySelectorAll('input[name="tidymode"]').forEach((i) => { i.onchange = mark; });
    mark();
    d.addEventListener("cancel", () => done(null));   // ESC ✓
    d.showModal();
  });
}
$$("[data-job]").forEach(
  (e) =>
    (e.onclick = () =>
      guard(async () => {
        const job = e.dataset.job;
        // 「整理永久记忆」「重建向量索引」是**全局**任务：后端 tidy 走
        // `queue_tidy_all(sid)`（忽略 sid、按"所有有意久记忆的会话"排队 ✓），
        // reindex 更是与会话无关 ✓ ⇒ 不能因为没选会话就把它们拦掉 ✗✓
        // （按钮提示本来就写着"不受上方会话选择限制" ✓ 原来前后矛盾 ✓
        //   于是「无视冷却」那个确认框**永远弹不出来** ✓ 2026-09-17 用户实测 ✓）
        const needsSession = job !== "tidy" && job !== "reindex";
        if (needsSession && !$("#jobSession").value) {
          throw Error("请先选择一个已有会话");
        }
        const payload = {
          sid: $("#jobSession").value || "",
          kind: job,
        };
        if (job === "tidy") {
          const mode = await askTidyMode();
          if (!mode) return;                       // 取消 ✓
          payload.force = mode === "all";           // 全部重新整理 → 无视冷却 ✓
        }
        const res = await api("/jobs", payload);
        // ★ 2026-09-27：整理/合并是"按会话排队"✓ 若一个会话都没排上 ⇒ 别喊"已开始"✗
        //   （用户实测：点了却没任何任务 ✗ 容易以为坏了 ✓）
        if (res && res.sessions === 0) {
          toast("没有需要处理的会话（这些会话当前没有常驻永久记忆）");
        } else {
          toast(payload.force ? "已开始全部重新整理" : "任务已进入后台队列");
        }
        await poll();
      })),
);
$("#export").onclick = () =>
  guard(async () => {
    const data = await api("/export");
    $("#exportText").value = JSON.stringify(data, null, 2);
    $("#downloadExport").classList.toggle("hide", window.parent !== window);
    $("#exportHint").textContent = "";
    $("#exportDialog").showModal();
  });
$("#closeExport").onclick = () => $("#exportDialog").close();
$("#copyExport").onclick = async () => {
  const field = $("#exportText");
  field.focus();
  field.select();
  try {
    await navigator.clipboard.writeText(field.value);
    $("#exportHint").textContent = "已复制完整内容";
  } catch {
    $("#exportHint").textContent = document.execCommand("copy")
      ? "已复制完整内容"
      : "内容已全选，请按 Ctrl+C（Mac为 ⌘C）复制";
  }
};
$("#downloadExport").onclick = () => {
  const blob = new Blob([$("#exportText").value], { type: "application/json" }),
    a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "alife-memory-export.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
};
for (let i = 1; i <= 32; i++)
  $("#level").add(new Option("L" + i + " · " + i + " 次压缩", i));
Object.entries(labels).forEach(([v, n]) =>
  $("#category").add(new Option(n, v)),
);

// ★ 2026-10-15（用户实拍："依然没有长名滚动"）：滚动样式**直接从 JS 注入** ✓
//   为什么：`style.css` 由 index.html 引入 ⇒ 浏览器缓存或框架静态缓存都可能让它**加载不上** ✗
//   而 app.js 本来就带版本号（app.js?v=2.22.x ✓）⇒ 只要新 app.js 到了，样式就**一定**生效 ✓
//   （同时补上一条**原来缺的规则**：菜单里候选条目的 hover 滚动 ✗）
function ensureMarqueeStyles() {
  if (document.getElementById("memz-marquee-style")) return;
  const st = document.createElement("style");
  st.id = "memz-marquee-style";
  st.textContent = `
.mmq{display:inline-block;max-width:100%;overflow:hidden;white-space:nowrap;vertical-align:bottom}
.mmq-in{display:inline-block}
.mmq-tx{padding-right:28px}
.mmq-tx + .mmq-tx{display:none}
.mmq.is-wide .mmq-tx + .mmq-tx{display:inline}
/* ★ 2026-10-15：必须带 !important ✗
   面板全局有一条 @media (prefers-reduced-motion: reduce){ * { animation:none !important } } ✗
   ⇒ 手机开了"减弱动态效果"时滚动会被**全局禁用** ✗（实测确认：这就是"怎么都不滚"的真原因 ✓）
   这里用**更高优先级 + !important** 压过它 ✓ */
.mmq.is-wide:hover .mmq-in,
.chain-item.is-on .mmq.is-wide .mmq-in,
.chain-box:hover .mmq.is-wide .mmq-in,
.chain-list .chain-item:hover .mmq.is-wide .mmq-in,
.plain-models .chain-item:hover .mmq.is-wide .mmq-in{animation:mmq-run 7s linear infinite !important}
.mmq.is-wide:hover .mmq-in{animation-duration:4.5s !important}
@keyframes mmq-run{from{transform:translateX(0)}to{transform:translateX(-50%)}}
/* 减弱动态效果：**放慢**而不是取消 ✓ */
@media (prefers-reduced-motion: reduce){
  .mmq.is-wide:hover .mmq-in,
  .chain-item.is-on .mmq.is-wide .mmq-in,
  .chain-box:hover .mmq.is-wide .mmq-in,
  .chain-list .chain-item:hover .mmq.is-wide .mmq-in{animation-duration:9s !important}
}
`;
  document.head.appendChild(st);
}
async function boot() {
  ensureMarqueeStyles();     // ★ 先把滚动样式注入进来（不依赖 style.css 是否被缓存 ✓）
  if (window.PluginPageContext && window.parent !== window)
    ctx = await window.PluginPageContext.ready();
  await poll();
  let draft;
  try {
    draft = JSON.parse(sessionStorage.getItem("alife-draft"));
  } catch {}
  if (draft?.configDirty) {
    await loadConfig();
    renderConfig({ ...config.settings, ...draft.config });
    // ★ 2026-10-14（用户实拍"保存失败"）：**绝不能用草稿里的旧 revision** ✗ 原来这行是
    //   `config.revision = draft.configRevision;` ⇒ 一次保存失败后草稿就把旧 revision 钉死 ✗
    //   ⇒ 之后**每次保存都 409（永久失败）** ✗ ⇒ revision 只认服务端刚返回的那个 ✓
    $("#dirty").textContent = "已恢复未保存草稿（版本以服务器为准 ✓）";
  }
  if (draft?.tab) await selectTab(draft.tab);
  if (draft?.nameDraft) {
    openName(draft.nameDraft.row);
    $("#nameValue").value = draft.nameDraft.name;
    $("#nameReason").value = draft.nameDraft.reason;
  }
  if (draft?.editor?.current) {
    current = draft.editor.current;
    if (current.kind === "new") {
      newMemory();
      $("#newSid").value = draft.editor.newSid || "";
    } else if (current.kind === "record") {
      renderRecord();
      showEditor();
    } else openFact(current.row);
    $("#editText").value = draft.editor.text;
    Object.entries(draft.editor.factPatch || {}).forEach(([k, v]) => {
      const e = $('#factFields [data-field="' + k + '"]');
      if (e) e.value = v;
    });
  }
  applyRefreshMode();
  if (
    window.matchMedia("(prefers-reduced-motion: reduce)").matches &&
    !forceMotion &&
    !localStorage.getItem("alife-motion-hint")
  ) {
    localStorage.setItem("alife-motion-hint", "1");
    toast("系统开启了“减少动态效果”，动效已关闭；点 ✨ 可强制开启");
  }
}
let shownFacts = [],
  graphMode = "relations",
  nameOffset = 0,
  selectedName = null;
const displayNames = {};

// 2026-09-18：关系/主体里常见**原始 ID**（qq:769690776）✗ 而名字表早就有 ✓
//   ⇒ 统一解析成名字显示 ✓ 原始 ID 放进 title 备查 ✓
//   ⚠️ 必须在**模块作用域**定义 ✓（早前版本误放在某个函数里 ⇒ 别处调用会 ReferenceError ✓）

const nameOf = (value) => {
  const v = String(value == null ? "" : value);
  if (v === "self" || v === "legacy:self") return "我";
  return displayNames[v] || v;
};

// 名字表是"打开名字页才加载"的 ✗ ⇒ 画像页可能还没数据 ✓
// 这里做一次**静默补载** ✓：拿不到就退回原始 ID ✓（绝不影响主流程 ✓）
async function ensureNames() {
  if (Object.keys(displayNames).length) return;
  try {
    const rows = await api("/names?" + new URLSearchParams({ query: "", offset: 0 }));
    rows.forEach((n) => {
      if (n && n.name) displayNames[n.id] = n.name;
    });
  } catch (e) {
    /* 静默 ✓ */
  }
}
const fixedLabels = {
  global: "全局记忆",
  self: "我",
  unscoped: "未分类 · 来源会话未确定",
};
const kindLabel = (kind) =>
  kind === "user"
    ? "人物"
    : kind === "self"
      ? "机器人自身"
      : kind === "global"
        ? "全局记忆"
        : "会话 / 群";
const displayLabel = (id) => {
  if (id === "self" || id === "legacy:self") return "我";
  const name = displayNames[id] || fixedLabels[id];
  return name ? name + " · " + id : id;
};
function renderGraph() {
  drawMemoryGraph(
    $("#relations"),
    shownFacts,
    graphMode,
    displayNames,
    (f) => openFact(f),
    focusGraphEntity,
    graphFilter,
  );
}
let graphFilter = null;
function clearGraphFocus() {
  if (!graphFilter) {
    $("#graphFocus").classList.add("hide");
    return;
  }
  graphFilter = null;
  $("#graphFocus").classList.add("hide");
  renderFactCards(shownFacts);
}
function focusGraphEntity(id) {
  const panel = $("#graphFocus");
  if (!id) {
    graphFilter = null;
    panel.classList.add("hide");
    renderFactCards(shownFacts);
    renderGraph();
    return;
  }
  graphFilter = id;
  const related = shownFacts.filter(
    (fact) =>
      fact.subject === id ||
      (fact.verified_relations || []).some(
        (relation) => relation.subject === id || relation.object === id,
      ),
  );
  renderFactCards(related);
  renderGraphFocus(id, related);
  renderGraph();
}
function renderGraphFocus(id, facts) {
  const rows = [];
  for (const fact of facts)
    for (const relation of fact.verified_relations || []) {
      if (relation.subject !== id && relation.object !== id) continue;
      const other = relation.subject === id ? relation.object : relation.subject;
      rows.push({ label: relation.predicate + " → " + displayLabel(other), fact });
    }
  const panel = $("#graphFocus");
  panel.innerHTML =
    '<div class="row"><strong>' +
    esc(displayLabel(id)) +
    '</strong><small class="muted">' +
    rows.length +
    ' 条联结 · 已筛选下方事实卡片</small><button id="graphClear">清除筛选</button></div>' +
    (rows.length
      ? '<div class="graph-focus-list">' +
        rows
          .map(
            (row, index) =>
              '<div class="graph-focus-row"><span>' +
              esc(row.label) +
              '</span><button data-focus-fact="' +
              index +
              '">编辑依据</button></div>',
          )
          .join("") +
        "</div>"
      : '<p class="muted">该实体在当前筛选页没有可展示的联结。</p>');
  panel.classList.remove("hide");
  $("#graphClear").onclick = () => focusGraphEntity(null);
  $$("[data-focus-fact]").forEach(
    (button) =>
      (button.onclick = () =>
        guard(() => openFact(rows[Number(button.dataset.focusFact)].fact))),
  );
}
$("#graphRelations").onclick = () => {
  graphMode = "relations";
  $("#graphRelations").setAttribute("aria-pressed", "true");
  $("#graphDimensions").setAttribute("aria-pressed", "false");
  renderGraph();
};
$("#graphDimensions").onclick = () => {
  graphMode = "dimensions";
  $("#graphRelations").setAttribute("aria-pressed", "false");
  $("#graphDimensions").setAttribute("aria-pressed", "true");
  renderGraph();
};
async function loadNames() {
  const rows = await api(
    "/names?" +
      new URLSearchParams({ query: $("#nameQuery").value, offset: nameOffset }),
  );
  rows.forEach((n) => {
    if (n.name) displayNames[n.id] = n.name;
  });
  $("#nameCards").innerHTML = rows.length
    ? rows
        .map((n, i) => {
          const stats = n.stats || {};
          const summary = (stats.summary || []).join(" · ") || n.identity_note || "";
          const aliases =
            [...new Set(n.history.map((h) => h.name))]
              .filter((x) => x !== n.name)
              .join("、") || "暂无";
          return `<article class="card"><span class="tag">${esc(kindLabel(n.kind))}</span><h3>${esc(n.name || n.label || "名称待补全")}</h3><small>${esc(n.id)}</small><p class="muted">${esc(summary)}</p><p class="muted">事实 ${stats.facts ?? 0} · 关系 ${stats.relations ?? 0} · 曾用名：${esc(aliases)}</p><footer><small>${n.updated ? date(n.updated) : "等待新消息或手动更新"}</small><button data-profile="${i}">查看画像</button><button data-name="${i}">查看与审校</button></footer></article>`;
        })
        .join("")
    : empty("未找到名称");
  $$("[data-name]").forEach(
    (b) => (b.onclick = () => openName(rows[Number(b.dataset.name)])),
  );
  $$("[data-profile]").forEach(
    (b) =>
      (b.onclick = () =>
        guard(() => openProfile(rows[Number(b.dataset.profile)].id))),
  );
  $("#namePage").textContent = "第 " + (nameOffset / 100 + 1) + " 页";
  $("#namePrev").disabled = nameOffset === 0;
  $("#nameNext").disabled = rows.length < 100;
}
let identityCurrent = null;
let identityPreviewAction = null;
function identityEsc(value) {
  return esc(String(value == null ? "" : value));
}
function identityAsk(title, body, okText, action) {
  $("#identityPreviewTitle").textContent = title;
  $("#identityPreviewBody").innerHTML = body;
  $("#identityPreviewOk").textContent = okText || "确认";
  identityPreviewAction = action || null;
  const dlg = $("#identityPreview");
  if (!dlg.open) dlg.showModal();
}
async function identityRefreshLinked() {
  const n = identityCurrent;
  if (!n) return;
  const box = $("#identityLinked");
  const data = await api("/identity/groups?entity_id=" + encodeURIComponent(n.id));
  const linked = (data.group || []).filter((x) => x !== n.id);
  if (!linked.length) {
    box.innerHTML = '<p class="muted">尚未关联其他' + (n.kind === "session" ? "群聊会话" : "账号") + "。</p>";
    return;
  }
  box.innerHTML =
    '<div class="muted">已关联：</div><div class="row">' +
    linked.map((x) => `<span class="tag">${identityEsc(x)} <button data-unlink="${identityEsc(x)}">解除关联</button></span>`).join(" ") +
    "</div>";
  $$("#identityLinked [data-unlink]").forEach((b) => {
    b.onclick = () => guard(async () => {
      if (!confirm("解除关联？\\n\\n解除后各自恢复独立召回；不会搬动或删除任何数据。")) return;
      await api("/identity/unlink", { entity_id: b.dataset.unlink });
      toast("已解除关联");
      await identityRefreshLinked();
      await loadNames();
    });
  });
}
async function identityRefreshMigrations() {
  const box = $("#identityMigrations");
  try {
    const data = await api("/identity/migrations");
    const rows = data.items || [];
    if (!rows.length) {
      box.innerHTML = '<p class="muted">暂无关联或迁移记录。</p>';
      return;
    }
    box.innerHTML = rows.map((m) => (
      `<div class="task"><strong>${identityEsc(m.mode)} · ${identityEsc(m.kind)}</strong> ` +
      `<span class="muted">${identityEsc(m.source_id)} → ${identityEsc(m.target_id)}</span>` +
      (m.undone_at ? ' <span class="muted">（已撤销）</span>' : "") +
      (m.undone_at ? "" : `<button data-undo="${identityEsc(m.id)}">撤销</button>`) +
      `</div>`
    )).join("");
    $$("#identityMigrations [data-undo]").forEach((b) => {
      b.onclick = () => guard(async () => {
        if (!confirm("撤销这次迁移？\\n\\n只有迁移涉及的行都未再被修改时才能撤销；有冲突会整次拒绝。")) return;
        try {
          await api("/identity/migrations/undo", { migration_id: b.dataset.undo });
          toast("已撤销迁移");
          await identityRefreshMigrations();
          await loadNames();
        } catch (e) {
          toast("无法撤销：" + e.message);
        }
      });
    });
  } catch (e) {
    box.innerHTML = '<p class="muted">迁移记录读取失败</p>';
  }
}
async function identityRefreshSelfAccounts() {
  const box = $("#selfAccountList");
  try {
    const data = await api("/identity/self-accounts");
    const rows = data.accounts || [];
    if (!rows.length) {
      box.innerHTML = '<p class="muted">尚未登记机器人账号（收到消息后会自动登记当前 self_id）。</p>';
      return;
    }
    box.innerHTML = rows.map((a) => {
      const current = a.account_id === data.current ? ' <span class="tag">当前</span>' : "";
      const status = a.status === "inactive" ? "已停用" : "启用";
      return `<div class="task"><strong>${identityEsc(a.account_id)}</strong>${current}` +
        ` <span class="muted">${identityEsc(status)} · ${identityEsc(a.source || "")}</span>` +
        `<button data-self-toggle="${identityEsc(a.account_id)}" data-status="${identityEsc(a.status)}">` +
        `${a.status === "inactive" ? "恢复" : "停用"}</button></div>`;
    }).join("");
    $$("#selfAccountList [data-self-toggle]").forEach((b) => {
      b.onclick = () => guard(async () => {
        const action = b.dataset.status === "inactive" ? "activate" : "deactivate";
        await api("/identity/self-accounts", { account_id: b.dataset.selfToggle, action });
        toast(action === "activate" ? "已恢复机器人账号" : "已停用机器人账号（旧记录仍识别为自己）");
        await identityRefreshSelfAccounts();
      });
    });
  } catch (e) {
    box.innerHTML = '<p class="muted">机器人账号读取失败</p>';
  }
}
$("#selfAccountAdd").onclick = () => guard(async () => {
  const value = $("#selfAccountInput").value.trim();
  if (!value) return toast("请输入机器人账号 ID");
  try {
    await api("/identity/self-accounts", { account_id: value, action: "add" });
    $("#selfAccountInput").value = "";
    toast("已添加机器人账号");
    await identityRefreshSelfAccounts();
  } catch (e) {
    toast(e.message);
  }
});
async function identityLoad(n) {
  identityCurrent = n;
  const sections = $("#identitySections");
  const selfBox = $("#selfAccountsSection");
  const isSelf = n.id === "self" || n.id === "legacy:self";
  if (isSelf) {
    sections.classList.add("hide");
    selfBox.classList.remove("hide");
    await identityRefreshSelfAccounts();
    return;
  }
  selfBox.classList.add("hide");
  if (n.id === "global" || n.id === "unscoped") {
    sections.classList.add("hide");
    return;
  }
  sections.classList.remove("hide");
  const isSession = n.kind === "session";
  $("#identityLinkTitle").textContent = isSession ? "关联群聊会话" : "关联账号（同一个人，多个号）";
  $("#identityLinkHelp").textContent = isSession
    ? "把当前群聊会话和其他群聊会话互相关联。关联后各自仍保留独立的原始记录和存档，继续各自记录和压缩；查询与召回时可以互相参考，来源仍标注各自会话。解除关联不会搬动或删除任何数据。"
    : "把当前账号和其他账号关联为同一个人。关联后各账号仍保留独立实体、称呼和历史，继续各自记录；召回、画像、搜索、事实去重合并按同一个人处理，任何一方聊天都能召回其他账号的记忆。解除关联不会搬动或删除任何数据。";
  $("#identityTarget").placeholder = isSession
    ? "输入群聊会话 ID（如 wx:gm:123456），或搜索群名"
    : "输入账号 ID（如 wx:123456），或搜索名字";
  $("#identityMigrateTarget").placeholder = isSession
    ? "输入目标群聊会话 ID（如 wx:gm:123456）"
    : "输入目标账号 ID（如 wx:123456）";
  $("#identitySearchResults").innerHTML = "";
  await identityRefreshLinked();
  await identityRefreshMigrations();
}
function identitySearchTarget() {
  const n = identityCurrent;
  const q = $("#identityTarget").value.trim();
  if (!n || !q) return;
  return guard(async () => {
    const rows = await api("/names?query=" + encodeURIComponent(q) + "&offset=0");
    const box = $("#identitySearchResults");
    const list = rows.filter((r) => r.id !== n.id).slice(0, 12);
    box.innerHTML = list.length
      ? list.map((r) => `<button data-fill="${identityEsc(r.id)}">${identityEsc(r.name || r.id)} · ${identityEsc(r.id)}</button>`).join(" ")
      : '<p class="muted">没有找到其他账号</p>';
    $$("#identitySearchResults [data-fill]").forEach((b) => {
      b.onclick = () => { $("#identityTarget").value = b.dataset.fill; };
    });
  });
}
function identityLinkPreview() {
  const n = identityCurrent;
  const target = $("#identityTarget").value.trim();
  if (!n || !target) return toast("请先填写要关联的账号 ID");
  return guard(async () => {
    let preview;
    try {
      preview = await api("/identity/link", {
        entity_ids: [n.id, target], kind: n.kind, apply: false,
      });
    } catch (e) {
      return toast(e.message);
    }
    const counts = preview.counts || {};
    const body =
      `<p>将把以下${n.kind === "session" ? "群聊会话" : "账号"}关联为同一个人：</p>` +
      `<p><strong>${identityEsc(n.id)}</strong> ↔ <strong>${identityEsc(target)}</strong></p>` +
      `<p>不会搬动记录或事实；仅改变查询、画像、合并时的身份归属。当前涉及记录 ${counts.records || 0} 条、事实 ${counts.facts || 0} 条。</p>` +
      `<p>操作可随时解除关联；解除后恢复独立召回。</p>`;
    identityAsk("确认" + (n.kind === "session" ? "关联群聊会话" : "关联账号") + "？", body, "确认关联", async () => {
      try {
        await api("/identity/link", {
          entity_ids: [n.id, target], kind: n.kind, apply: true,
          plan_hash: preview.plan_hash || "",
        });
        toast("已关联（可随时解除）");
        await identityRefreshLinked();
        await loadNames();
      } catch (e) {
        toast(e.message);
      }
    });
  });
}
function identityMigratePreview(mode) {
  const n = identityCurrent;
  const target = $(mode === "rename" ? "#identityRenameTarget" : "#identityMigrateTarget").value.trim();
  if (!n || !target) return toast("请先填写目标 ID");
  return guard(async () => {
    let preview;
    try {
      preview = await api("/identity/migrate", {
        source_id: n.id, target_id: target, kind: n.kind, mode,
        apply: false,
      });
    } catch (e) {
      return toast(e.message);
    }
    const c = preview.counts || {};
    const body =
      `<p><strong>${identityEsc(n.id)} → ${identityEsc(target)}</strong>（${mode === "rename" ? "修改 ID" : "迁移"}）</p>` +
      `<p>将迁移：记录 ${c.records || 0} 条、事实 ${c.facts || 0} 条、关系 ${c.facts || 0} 项、名字历史 ${c.names || 0} 条、待处理任务 ${c.jobs || 0} 条、短码 ${c.short_ids || 0} 项。</p>` +
      `<p>旧${n.kind === "session" ? "群" : "账号"}将停用，只保留别名；迁移前会保存快照，可在“关联与迁移记录”撤销。</p>`;
    identityAsk(mode === "rename" ? "确认修改账号 ID？" : "确认迁移？", body, "确认" + (mode === "rename" ? "修改" : "迁移"), async () => {
      try {
        await api("/identity/migrate", {
          source_id: n.id, target_id: target, kind: n.kind, mode,
          apply: true, plan_hash: preview.plan_hash || "",
        });
        toast("已完成：" + n.id + " → " + target);
        $("#nameEditor").close();
        await loadNames();
      } catch (e) {
        toast(e.message);
      }
    });
  });
}
$("#identitySearch").onclick = () => identitySearchTarget();
$("#identityLinkPreview").onclick = () => identityLinkPreview();
$("#identityMigratePreview").onclick = () => identityMigratePreview("migrate");
$("#identityRenamePreview").onclick = () => identityMigratePreview("rename");
$("#identityPreviewCancel").onclick = () => { identityPreviewAction = null; $("#identityPreview").close(); };
$("#identityPreviewClose").onclick = () => { identityPreviewAction = null; $("#identityPreview").close(); };
$("#identityPreviewOk").onclick = () => {
  const action = identityPreviewAction;
  identityPreviewAction = null;
  $("#identityPreview").close();
  if (action) action();
};

function openName(n) {
  $$(".dialog-error").forEach((e) => e.remove());
  selectedName = n;
  $("#nameIdentity").textContent =
    (n.id === "self" || n.id === "legacy:self" ? "我" : n.id) + " · " + (n.identity_note || "");
  $("#lookupName").disabled = !n.lookup_id;
  $("#lookupName").title = n.lookup_id
    ? "按稳定账号查询平台名称"
    : "迁移归档区没有可确认的平台账号，请手动补充称呼";
  $("#nameValue").value = n.name;
  $("#nameReason").value = "";
  $("#nameHistory").innerHTML =
    n.history
      .map(
        (h) =>
          `<div class="task"><strong>${esc(h.name)}</strong><small>${date(h.observed)} · ${esc(h.source)}<br>${esc(h.context)} ${esc(h.reason)}</small>${h.name === n.name ? "" : `<button data-setname="${esc(h.name)}">设为当前名</button>`}</div>`,
      )
      .join("") || '<p class="muted">尚无名称记录</p>';
  $$("#nameHistory [data-setname]").forEach(
    (b) =>
      (b.onclick = () =>
        guard(async () => {
          await api("/names", {
            entity_id: n.id,
            name: b.dataset.setname,
            revision: n.revision,
            reason: "恢复到曾用名",
          });
          toast("已切换当前称呼");
          $("#nameEditor").close();
          await loadNames();
        })),
  );
  if (!$("#nameEditor").open) $("#nameEditor").showModal();
  identityLoad(n).catch(() => {});
}
$("#searchNames").onclick = () =>
  guard(() => {
    nameOffset = 0;
    return loadNames();
  });
const oocState = {
  items: [],
  filter: "all",
  currentId: "",
  selected: new Set(),
  dismissed: new Set(),
  previews: {},
  includeSkipped: false,
  busy: false,
};
let oocConfirmAction = null;
function oocAskConfirm({ title, sub, body, okText, onOk }) {
  $("#oocConfirmTitle").textContent = title || "确认操作？";
  $("#oocConfirmSub").textContent = sub || "";
  $("#oocConfirmBody").innerHTML = body || "";
  $("#oocConfirmOk").textContent = okText || "确认";
  oocConfirmAction = onOk || null;
  $("#oocConfirm").classList.add("show");
}
function oocBadge(tier) {
  return {
    bad: '<span class="ooc-badge bad">确定失态</span>',
    gray: '<span class="ooc-badge gray">灰区待复核</span>',
    pure: '<span class="ooc-badge pure">纯失态摘要</span>',
    mixed: '<span class="ooc-badge mixed">混合摘要</span>',
  }[tier] || "";
}
function oocVisible() {
  return oocState.items.filter((x) => {
    if (oocState.dismissed.has(x.id)) return false;
    if (oocState.filter === "all") return true;
    return x.tier === oocState.filter;
  });
}
function oocCounts() {
  const counts = { all: 0, bad: 0, gray: 0, pure: 0, mixed: 0 };
  for (const item of oocState.items) {
    if (oocState.dismissed.has(item.id)) continue;
    counts.all += 1;
    if (counts[item.tier] !== undefined) counts[item.tier] += 1;
  }
  return counts;
}
function oocSetFilter(next) {
  oocState.filter = next;
  const rows = oocVisible();
  if (rows.length && !rows.some((x) => x.id === oocState.currentId)) {
    oocState.currentId = rows[0].id;
  }
  oocRender();
}
function oocResultText(res) {
  if (!res) return "";
  const parts = [];
  if (res.keep) parts.push("保留 " + res.keep);
  if (res.correct) parts.push("纠正 " + res.correct);
  if (res.merge) parts.push("合并 " + res.merge);
  if (res.retract) parts.push("撤回 " + res.retract);
  return parts.join(" · ") || "未改动";
}
function oocUpdateSelectionBar() {
  const n = oocState.selected.size;
  $("#oocSelectbar").classList.toggle("show", n > 0);
  $("#oocSelCount").textContent = "已选 " + n + " 条";
  const rows = oocVisible();
  const all = rows.length && rows.every((x) => oocState.selected.has(x.id));
  const some = rows.some((x) => oocState.selected.has(x.id));
  const allBox = $("#oocSelectAll");
  if (allBox) {
    allBox.checked = !!all;
    allBox.indeterminate = !all && some;
  }
  const types = new Set(
    [...oocState.selected]
      .map((id) => oocState.items.find((x) => x.id === id)?.tier)
      .filter(Boolean),
  );
  const label =
    types.size === 1
      ? types.has("bad") || types.has("pure")
        ? "一键移入回收站（" + n + "）"
        : types.has("gray")
          ? "一键复核所选（" + n + "）"
          : "一键生成改写预览（" + n + "）"
      : "一键处理所选（" + n + "）";
  $("#oocBatchOne").textContent = label;
  const canTrash = types.has("gray") || types.has("mixed");
  const trashBtn = $("#oocBatchTrash");
  if (trashBtn) {
    trashBtn.classList.toggle("hide", !canTrash);
    trashBtn.textContent = "移入回收站（" + n + "）";
  }
}
function oocRenderStats() {
  const c = oocCounts();
  const cards = [
    ["all", c.all, "全部条目", "扫描结果"],
    ["bad", c.bad, "确定失态", "可直接移入回收站"],
    ["gray", c.gray, "灰区待复核", "需要确认或模型复核"],
    ["archive", c.pure + c.mixed, "摘要问题", c.mixed + " 条混合 · " + c.pure + " 条纯失态"],
  ];
  $("#oocStats").innerHTML = cards
    .map(
      ([key, n, title, sub]) =>
        `<button class="ooc-stat ${oocState.filter === key ? "active" : ""}" data-ooc-filter="${key}"><b>${n}</b><span>${title}</span><small class="muted">${sub}</small></button>`,
    )
    .join("");
  $$("#oocStats [data-ooc-filter]").forEach((b) => {
    b.onclick = () => oocSetFilter(b.dataset.oocFilter === "archive" ? "mixed" : b.dataset.oocFilter);
  });
  const tabs = [
    ["all", "全部", c.all],
    ["bad", "确定失态", c.bad],
    ["gray", "灰区", c.gray],
    ["pure", "纯失态摘要", c.pure],
    ["mixed", "混合摘要", c.mixed],
  ];
  $("#oocTabs").innerHTML = tabs
    .map(
      ([key, label, n]) =>
        `<button class="ooc-tab ${oocState.filter === key ? "on" : ""}" data-ooc-tab="${key}">${label} ${n}</button>`,
    )
    .join("");
  $$("#oocTabs [data-ooc-tab]").forEach((b) => {
    b.onclick = () => oocSetFilter(b.dataset.oocTab);
  });
}
function oocRenderList() {
  const rows = oocVisible();
  const head =
    '<div class="ooc-list-head"><label class="ooc-check"><input type="checkbox" id="oocSelectAll">全选当前列表（' +
    rows.length +
    "）</label><span>点条目看详情</span></div>";
  if (!rows.length) {
    $("#oocList").innerHTML = head + '<p class="muted" style="padding:14px;font-size:12px">这一类没有待处理条目。</p>';
    oocUpdateSelectionBar();
    return;
  }
  $("#oocList").innerHTML =
    head +
    rows
      .map(
        (x) =>
          '<div class="ooc-item-wrap"><label class="ooc-check" title="勾选后可批量处理"><input type="checkbox" class="ooc-item-check" data-ooc-id="' +
          esc(x.id) +
          '" ' +
          (oocState.selected.has(x.id) ? "checked" : "") +
          '></label><button class="ooc-item ' +
          (x.id === oocState.currentId ? "on" : "") +
          '" data-ooc-open="' +
          esc(x.id) +
          '"><div class="ooc-top">' +
          oocBadge(x.tier) +
          "<small>" +
          esc(x.time || (x.kind === "archive" ? "L" + (x.level || "?") : "")) +
          '</small></div><div class="ooc-excerpt">' +
          esc(x.kind === "archive" ? x.summary : x.content) +
          '</div><div class="ooc-meta">' +
          esc(x.kind === "archive" ? "会话摘要" : x.subject_name || x.subject || "") +
          " · " +
          esc(x.kind === "archive" ? "摘要" : labels[x.category] || x.category || "未分类") +
          (x.kind === "fact" && x.importance ? " · 重要度 " + x.importance : "") +
          "</div></button></div>",
      )
      .join("");
  $$("#oocList [data-ooc-open]").forEach((b) => {
    b.onclick = () => {
      oocState.currentId = b.dataset.oocOpen;
      oocRenderList();
      oocRenderDetail();
    };
  });
  $$("#oocList .ooc-item-check").forEach((box) => {
    box.onchange = () => {
      if (box.checked) oocState.selected.add(box.dataset.oocId);
      else oocState.selected.delete(box.dataset.oocId);
      oocUpdateSelectionBar();
    };
  });
  const allBox = $("#oocSelectAll");
  if (allBox) {
    allBox.onchange = () => {
      rows.forEach((x) => (allBox.checked ? oocState.selected.add(x.id) : oocState.selected.delete(x.id)));
      oocRenderList();
      oocUpdateSelectionBar();
    };
  }
  oocUpdateSelectionBar();
}
function oocEvidenceHtml(item) {
  const rows = (item.evidence || [])
    .map(
      (e) =>
        '<div class="ooc-evidence"><p>“' +
        esc(e.text || "") +
        '”</p><small>' +
        esc(e.who || "") +
        (e.when ? " · " + esc(e.when) : "") +
        "</small></div>",
    )
    .join("");
  return rows ? '<div class="ooc-block"><div class="ooc-label">原文证据</div>' + rows + "</div>" : "";
}
function oocRenderDetail() {
  const item = oocState.items.find((x) => x.id === oocState.currentId);
  if (!item) {
    $("#oocDetail").innerHTML = '<p class="muted" style="font-size:12px">选择左侧条目查看详情。</p>';
    return;
  }
  if (item.kind === "archive") {
    const preview = oocState.previews[item.id];
    if (item.tier === "mixed") {
      const diff = preview
        ? '<div class="ooc-diff"><div class="old"><b>原摘要</b><br>' +
          esc(preview.old) +
          '</div><div class="new"><b>改写后</b><br>' +
          esc(preview.new) +
          "</div></div>"
        : '<p class="muted" style="font-size:12px">还没有生成改写预览。点下面按钮让压缩模型只删除失态句；预览不会写入。</p>';
      $("#oocDetail").innerHTML =
        '<div class="ooc-detail-head">' +
        oocBadge(item.tier) +
        "<h3>L" +
        esc(item.level || "?") +
        " 摘要 · " +
        esc(item.summary.slice(0, 40)) +
        "</h3></div>" +
        '<div class="ooc-block"><div class="ooc-label">这条摘要（完整）</div><div class="ooc-text">' +
        esc(item.summary) +
        "</div></div>" +
        '<div class="ooc-block"><div class="ooc-label">这条摘要为什么会出现在这里</div><div class="ooc-why">' +
        esc(item.why || "") +
        "</div></div>" +
        '<div class="ooc-block"><div class="ooc-label">改写对比（只删失态句）</div>' +
        diff +
        "</div>" +
        '<div class="ooc-actions">' +
        (preview
          ? '<button class="primary" data-ooc-act="apply" data-ooc-id="' +
            esc(item.id) +
            '">确认写入（旧版本可恢复）</button><button data-ooc-act="preview" data-ooc-id="' +
            esc(item.id) +
            '">重新生成预览</button>'
          : '<button class="primary" data-ooc-act="preview" data-ooc-id="' +
            esc(item.id) +
            '">生成改写预览</button>') +
        '<button data-ooc-act="edit" data-ooc-id="' +
        esc(item.id) +
        '">编辑摘要</button>' +
        '<button class="quiet" data-ooc-act="keep" data-ooc-id="' +
        esc(item.id) +
        '">跳过这条</button></div><div class="ooc-note">' +
        esc(item.why || "") +
        " 确认写入后会保留旧摘要版本；父级存档会同步更新。</div>";
    } else {
      $("#oocDetail").innerHTML =
        '<div class="ooc-detail-head">' +
        oocBadge(item.tier) +
        "<h3>L" +
        esc(item.level || "?") +
        " 摘要 · " +
        esc(item.summary.slice(0, 40)) +
        "</h3></div>" +
        '<div class="ooc-block"><div class="ooc-label">这条摘要</div><div class="ooc-text">' +
        esc(item.summary) +
        "</div></div>" +
        '<div class="ooc-block"><div class="ooc-label">为什么被标出来</div><div class="ooc-why">' +
        esc(item.why || "") +
        "</div></div>" +
        '<div class="ooc-actions"><button class="primary" data-ooc-act="trash" data-ooc-id="' +
        esc(item.id) +
        '">移入回收站</button><button data-ooc-act="edit" data-ooc-id="' +
        esc(item.id) +
        '">编辑摘要</button><button class="quiet" data-ooc-act="keep" data-ooc-id="' +
        esc(item.id) +
        '">不是失态，保留</button></div><div class="ooc-note">' +
        esc(item.why || "") +
        "</div>";
    }
  } else {
    const buttons =
      item.tier === "bad"
        ? '<button class="primary" data-ooc-act="trash" data-ooc-id="' +
          esc(item.id) +
          '">移入回收站</button><button data-ooc-act="edit" data-ooc-id="' +
          esc(item.id) +
          '">编辑事实</button><button class="quiet" data-ooc-act="keep" data-ooc-id="' +
          esc(item.id) +
          '">不是失态，保留</button>'
        : '<button class="primary" data-ooc-act="review" data-ooc-id="' +
          esc(item.id) +
          '">让审计模型复核这条</button><button data-ooc-act="edit" data-ooc-id="' +
          esc(item.id) +
          '">编辑事实</button><button class="danger" data-ooc-act="trash" data-ooc-id="' +
          esc(item.id) +
          '">确认是失态，移入回收站</button><button class="quiet" data-ooc-act="keep" data-ooc-id="' +
          esc(item.id) +
          '">不是失态，保留</button>';
    $("#oocDetail").innerHTML =
      '<div class="ooc-detail-head">' +
      oocBadge(item.tier) +
      "<h3>" +
      esc(item.content) +
      "</h3></div>" +
      '<div class="ooc-block"><div class="ooc-label">这条记忆</div><div class="ooc-text">' +
      esc(item.content) +
      '</div><div class="ooc-meta muted" style="font-size:11px;margin-top:5px">' +
      esc(item.subject_name || item.subject || "") +
      " · " +
      esc(labels[item.category] || item.category || "未分类") +
      (item.importance ? " · 重要度 " + item.importance : "") +
      (item.sid ? " · " + esc(item.sid) : "") +
      "</div></div>" +
      '<div class="ooc-block"><div class="ooc-label">为什么被标出来</div><div class="ooc-why">' +
      esc(item.why || "") +
      "</div></div>" +
      oocEvidenceHtml(item) +
      '<div class="ooc-actions">' +
      buttons +
      '</div><div class="ooc-note">' +
      (item.tier === "bad"
        ? "移入回收站后可在「回收站」还原；会保留旧版本。"
        : "让审计模型复核会读取原文，结果可能是保留、纠正或撤回；不会直接删除。") +
      "</div>";
  }
  $$("#oocDetail [data-ooc-act]").forEach((b) => {
    b.onclick = () => guard(() => oocDoAction(b.dataset.oocAct, b.dataset.oocId));
  });
}
function oocSyncRescanButton() {
  const button = $("#oocRescanAll");
  if (!button) return;
  button.textContent = oocState.includeSkipped
    ? "隐藏已跳过（默认扫描）"
    : "再次扫描（包括已跳过）";
  button.classList.toggle("on", oocState.includeSkipped);
}
function oocRender() {
  oocSyncRescanButton();
  oocRenderStats();
  oocRenderList();
  oocRenderDetail();
}
async function oocReload() {
  const report = await api("/maintenance/ooc/scan" + (oocState.includeSkipped ? "?include_skipped=1" : ""));
  oocState.items = Array.isArray(report.items) ? report.items : [];
  oocState.previews = {};
  const present = new Set(oocState.items.map((x) => x.id));
  for (const id of [...oocState.selected]) {
    if (!present.has(id)) oocState.selected.delete(id);
  }
  const visible = oocVisible();
  if (!visible.some((x) => x.id === oocState.currentId)) {
    oocState.currentId = visible[0]?.id || "";
  }
  oocRender();
  const c = oocCounts();
  const skipped = Number(report.skipped || 0);
  const hint = $("#oocHint");
  if (hint) {
    hint.textContent =
      "扫描完成：确定失态 " +
      c.bad +
      " 条 · 灰区待复核 " +
      c.gray +
      " 条 · 纯失态摘要 " +
      c.pure +
      " 条 · 混合摘要 " +
      c.mixed +
      " 条" +
      (skipped ? " · 已跳过 " + skipped + " 条" : "") +
      "；先逐条确认，或勾选后一键处理（只移入回收站，可还原；永久记忆不处理）";
  }
}
async function oocOpen(filter) {
  const dialog = $("#oocDialog");
  if (!dialog.open) dialog.showModal();
  if (filter) oocState.filter = filter;
  oocState.dismissed.clear();
  oocState.previews = {};
  oocState.includeSkipped = false;
  oocState.currentId = "";
  oocRender();
  await oocReload();
}
async function oocTrash(item) {
  await api("/edit", {
    kind: item.kind === "fact" ? "fact" : "record",
    target: item.id,
    patch: { deleted: true },
    reason: "失态过滤：手动移入回收站",
  });
  toast("已移入回收站（可在回收站还原）");
}
async function oocPersistSkip(item, decision) {
  await api("/maintenance/ooc/skip", {
    kind: item.kind === "fact" ? "fact" : "archive",
    id: item.id,
    revision: Number(item.revision || 0),
    decision: decision || "keep",
  });
}
async function oocDoAction(act, id) {
  const item = oocState.items.find((x) => x.id === id);
  if (!item) return;
  if (act === "keep") {
    try {
      await oocPersistSkip(item, "keep");
    } catch (e) {
      toast("这条记忆已变化，正在重新扫描");
      await oocReload();
      return;
    }
    oocState.dismissed.add(id);
    oocState.selected.delete(id);
    toast("已保留；下次扫描不会再显示（内容变动后会重新检查）");
    oocRender();
    return;
  }
  if (act === "edit") {
    $("#oocDialog").close();
    if (item.kind === "fact") await openFact({ id: item.id });
    else await openRecord(item.id);
    return;
  }
  if (act === "trash") {
    await oocTrash(item);
    oocState.selected.delete(id);
    await oocReload();
    return;
  }
  if (act === "review") {
    oocAskConfirm({
      title: "调用审计模型复核这条？",
      sub: "会读取这条事实和原文证据；可能产生模型费用，结果只会保留、纠正、合并或撤回。",
      body:
        '<div class="line"><b>这条记忆</b><span>' +
        esc(item.content) +
        "</span></div>" +
        '<div class="ooc-confirm-note">复核结果会写入版本，可随时还原；不会直接删除原文。</div>',
      okText: "开始复核",
      onOk: async () => {
        const res = await api("/maintenance/ooc/review", { ids: [id] });
        toast("审计模型复核完成：" + oocResultText(res.results && res.results[0]));
        await oocReload();
      },
    });
    return;
  }
  if (act === "preview") {
    oocAskConfirm({
      title: "调用压缩模型生成改写预览？",
      sub: "只生成预览，不会写入记忆；会调用一次压缩模型，可能产生费用。",
      body:
        '<div class="line"><b>原摘要</b><span>' +
        esc(item.summary) +
        "</span></div>" +
        '<div class="ooc-confirm-note">生成后会显示原摘要与改写后的对比，你确认后才会写入。</div>',
      okText: "确认生成预览",
      onOk: async () => {
        const res = await api("/maintenance/ooc/archives/rewrite", {
          apply: false,
          id: item.id,
        });
        if (!res.id || res.new === res.old) {
          toast("模型判定这条摘要无需改动");
          return;
        }
        oocState.previews[id] = { old: res.old || "", new: res.new || "" };
        oocRenderDetail();
        toast("已生成改写预览，确认后才会写入");
      },
    });
    return;
  }
  if (act === "apply") {
    const preview = oocState.previews[id];
    if (!preview) return toast("请先生成改写预览");
    oocAskConfirm({
      title: "确认写入改写后的摘要？",
      sub: "只删除失态句，其余信息保持不变；旧摘要会留版本可恢复。",
      body:
        '<div class="line"><b>原摘要</b><span>' +
        esc(preview.old) +
        "</span></div>" +
        '<div class="line"><b>改写后</b><span>' +
        esc(preview.new) +
        "</span></div>" +
        '<div class="ooc-confirm-note">确认后写入摘要并同步父级存档；旧版本可在记录历史中恢复。</div>',
      okText: "确认写入",
      onOk: async () => {
        const res = await api("/maintenance/ooc/archives/rewrite", {
          apply: true,
          id,
          summary: preview.new,
        });
        toast(res.changed ? "已写入改写后的摘要（旧版本可恢复）" : "摘要没有变化");
        oocState.selected.delete(id);
        await oocReload();
      },
    });
  }
}
function oocConfirmLines(chosen) {
  const counts = { bad: 0, gray: 0, pure: 0, mixed: 0 };
  chosen.forEach((x) => {
    if (counts[x.tier] !== undefined) counts[x.tier] += 1;
  });
  const lines = [];
  if (counts.bad) lines.push('<div class="line"><b>' + counts.bad + " 条确定失态</b><span>移入回收站（可还原）</span></div>");
  if (counts.pure) lines.push('<div class="line"><b>' + counts.pure + " 条纯失态摘要</b><span>移入回收站（可还原）</span></div>");
  if (counts.gray) lines.push('<div class="line"><b>' + counts.gray + " 条灰区</b><span>调用审计模型逐条复核：可能保留、纠正或撤回，不会直接删除</span></div>");
  if (counts.mixed) lines.push('<div class="line"><b>' + counts.mixed + " 条混合摘要</b><span>调用压缩模型逐条生成改写预览（不写入）；预览后再确认写入（旧版本可恢复）</span></div>");
  return lines.join("") + '<div class="ooc-confirm-note">处理后会显示每条结果；所有改动都会留版本或进入回收站，可随时还原。永久记忆和锁定记忆不会被处理。</div>';
}
function oocTrashConfirmLines(chosen) {
  const counts = { bad: 0, gray: 0, pure: 0, mixed: 0 };
  chosen.forEach((x) => {
    if (counts[x.tier] !== undefined) counts[x.tier] += 1;
  });
  const lines = [];
  if (counts.bad) lines.push('<div class="line"><b>' + counts.bad + " 条确定失态</b><span>移入回收站（可还原）</span></div>");
  if (counts.gray) lines.push('<div class="line"><b>' + counts.gray + " 条灰区</b><span>移入回收站（可还原）</span></div>");
  if (counts.pure) lines.push('<div class="line"><b>' + counts.pure + " 条纯失态摘要</b><span>移入回收站（可还原）</span></div>");
  if (counts.mixed) lines.push('<div class="line"><b>' + counts.mixed + " 条混合摘要</b><span>整条摘要移入回收站（可还原，不重写）</span></div>");
  return lines.join("") + '<div class="ooc-confirm-note">不会调用模型，直接移入回收站；之后可在回收站还原。混合摘要整条移入回收站，不会改写正文。</div>';
}
async function oocTrashSelected() {
  const chosen = [...oocState.selected]
    .map((id) => oocState.items.find((x) => x.id === id))
    .filter(Boolean);
  if (!chosen.length) return toast("先勾选条目");
  oocAskConfirm({
    title: "把所选 " + chosen.length + " 条移入回收站？",
    sub: "不调用模型；移入回收站后可在回收站还原。",
    body: oocTrashConfirmLines(chosen),
    okText: "移入回收站",
    onOk: async () => {
      let ok = 0;
      let failed = 0;
      for (const item of chosen) {
        try {
          await oocTrash(item);
          ok += 1;
          oocState.selected.delete(item.id);
        } catch (e) {
          failed += 1;
        }
      }
      oocState.selected.clear();
      await oocReload();
      toast("已移入回收站 " + ok + " 条（可还原）" + (failed ? " · 失败 " + failed : ""));
    },
  });
}
async function oocProcessSelected() {
  const chosen = [...oocState.selected]
    .map((id) => oocState.items.find((x) => x.id === id))
    .filter(Boolean);
  if (!chosen.length) return;
  $("#oocConfirm").classList.remove("show");
  const summary = { trash: 0, review: 0, rewrite: 0, failed: 0 };
  const pendingMixed = [];
  for (const item of chosen) {
    try {
      if (item.tier === "bad" || item.tier === "pure") {
        await oocTrash(item);
        summary.trash += 1;
        oocState.selected.delete(item.id);
      } else if (item.tier === "gray") {
        await api("/maintenance/ooc/review", { ids: [item.id] });
        summary.review += 1;
        oocState.selected.delete(item.id);
      } else if (item.tier === "mixed") {
        const preview = await api("/maintenance/ooc/archives/rewrite", {
          apply: false,
          id: item.id,
        });
        if (preview.id && preview.new && preview.new !== preview.old) {
          oocState.previews[item.id] = {
            old: preview.old || "",
            new: preview.new || "",
          };
          pendingMixed.push({ item, preview });
        } else {
          summary.rewrite += 1;
          oocState.selected.delete(item.id);
        }
      }
    } catch (e) {
      summary.failed += 1;
    }
  }
  if (pendingMixed.length) {
    const lines = pendingMixed
      .map(
        (x) =>
          '<div class="line"><b>' +
          esc(x.item.summary.slice(0, 24)) +
          "</b><span>" +
          esc(x.preview.new) +
          "</span></div>",
      )
      .join("");
    oocAskConfirm({
      title: "预览已生成，确认写入 " + pendingMixed.length + " 条改写后的摘要？",
      sub: "上一步只生成预览，没有写入；确认后才会写入并保留旧版本。",
      body:
        lines +
        '<div class="ooc-confirm-note">确认写入后旧摘要可在记录历史中恢复，父级存档会同步更新。</div>',
      okText: "确认写入",
      onOk: async () => {
        for (const x of pendingMixed) {
          try {
            await api("/maintenance/ooc/archives/rewrite", {
              apply: true,
              id: x.item.id,
              summary: x.preview.new,
            });
            summary.rewrite += 1;
            oocState.selected.delete(x.item.id);
          } catch (e) {
            summary.failed += 1;
          }
        }
        oocState.selected.clear();
        await oocReload();
        toast(
          "已处理 " +
            (summary.trash + summary.review + summary.rewrite) +
            " 条：移入回收站 " +
            summary.trash +
            " · 审计复核 " +
            summary.review +
            " · 摘要重写 " +
            summary.rewrite +
            (summary.failed ? " · 失败 " + summary.failed : ""),
        );
      },
    });
    return;
  }
  oocState.selected.clear();
  await oocReload();
  toast(
    "已处理 " +
      (summary.trash + summary.review + summary.rewrite) +
      " 条：移入回收站 " +
      summary.trash +
      " · 审计复核 " +
      summary.review +
      " · 摘要重写 " +
      summary.rewrite +
      (summary.failed ? " · 失败 " + summary.failed : ""),
  );
}
$("#oocClose").onclick = () => $("#oocDialog").close();
$("#oocClearSel").onclick = () => {
  oocState.selected.clear();
  oocRenderList();
};
$("#oocBatchKeep").onclick = () =>
  guard(async () => {
    const chosen = [...oocState.selected]
      .map((id) => oocState.items.find((x) => x.id === id))
      .filter(Boolean);
    if (!chosen.length) return toast("先勾选条目");
    let ok = 0;
    let failed = 0;
    for (const item of chosen) {
      try {
        await oocPersistSkip(item, "keep");
        oocState.dismissed.add(item.id);
        oocState.selected.delete(item.id);
        ok += 1;
      } catch (e) {
        failed += 1;
      }
    }
    oocRender();
    toast(
      "已保留 " +
        ok +
        " 条，下次扫描不再显示（内容变动后会重新检查）" +
        (failed ? " · 失败 " + failed : ""),
    );
  });
$("#oocRescanAll").onclick = () =>
  guard(async () => {
    oocState.includeSkipped = !oocState.includeSkipped;
    if (oocState.includeSkipped) oocState.dismissed.clear();
    await oocReload();
  });
$("#oocBatchTrash").onclick = () => oocTrashSelected();
$("#oocBatchOne").onclick = () => {
  const chosen = [...oocState.selected]
    .map((id) => oocState.items.find((x) => x.id === id))
    .filter(Boolean);
  if (!chosen.length) return toast("先勾选条目");
  oocAskConfirm({
    title: "确认处理所选条目？",
    sub: "所有改动都会留下版本或进入回收站，可随时还原。",
    body: oocConfirmLines(chosen),
    okText: "确认处理",
    onOk: oocProcessSelected,
  });
};
$("#oocConfirmCancel").onclick = () => {
  oocConfirmAction = null;
  $("#oocConfirm").classList.remove("show");
};
$("#oocConfirmOk").onclick = () =>
  guard(async () => {
    const action = oocConfirmAction;
    oocConfirmAction = null;
    $("#oocConfirm").classList.remove("show");
    if (action) await action();
  });
$("#oocOpen").onclick = () => guard(() => oocOpen());
$("#repairNames").onclick = () =>
  guard(async () => {
    const button = $("#repairNames");
    button.disabled = true;
    try {
      const report = await api("/maintenance/names", {});
      $("#repairNamesHint").textContent = report.repaired.length
        ? "已修复 " +
          report.repaired.length +
          " 个昵称：" +
          report.repaired.map((item) => item.name).join("、")
        : "没有发现被第三方插件改写的昵称";
      await loadNames();
    } finally {
      button.disabled = false;
    }
  });
function renderBootstrapNotice(info) {
  const box = $("#bootstrapNotice");
  if (!box) return;
  const active = info && info.merge_plugin && info.count && !info.reviewed;
  box.classList.toggle("hide", !active);
  if (!active) return;
  $("#bootstrapNoticeText").textContent =
    "检测到 " +
    info.merge_plugin +
    " 会改写会话上下文：库中有 " +
    info.count +
    " 个会话的历史播种记录无法确认来源，可能混入了其他会话。" +
    "如果你是先装记忆插件、后装合并插件，这些记录通常是正常的，可以保留。";
}
$("#bootstrapGo").onclick = () => selectTab("tasks");
$("#bootstrapKeep").onclick = () =>
  guard(async () => {
    await api("/maintenance/bootstrap/review", {});
    await poll();
  });
$("#purgeBootstrap").onclick = () =>
  guard(async () => {
    const button = $("#purgeBootstrap");
    button.disabled = true;
    try {
      const report = await api("/maintenance/bootstrap", {});
      $("#purgeBootstrapHint").textContent = report.removed
        ? "已清理 " +
          report.removed +
          " 条（涉及 " +
          report.sessions +
          " 个会话）· 原文保留可恢复"
        : "没有发现历史播种记录";
      await poll();
    } finally {
      button.disabled = false;
    }
  });
$("#cleanupTools").onclick = () =>
  guard(async () => {
    const button = $("#cleanupTools");
    button.disabled = true;
    try {
      const report = await api("/maintenance/tools", {});
      $("#cleanupToolsHint").textContent =
        "已清理：移除 " +
        report.removed +
        " 条 · 重写 " +
        report.rewritten +
        " 条 · 约省 " +
        report.freed_chars +
        " 字符（原文保留）";
      await poll();
    } finally {
      button.disabled = false;
    }
  });
async function maybeAskNameBatch() {
  if (localStorage.getItem("alife-name-batch") === "off") return;
  if (sessionStorage.getItem("alife-name-batch-shown") === "1") return;
  let rows = [];
  try {
    rows = await api("/names?offset=0");
  } catch {
    return;
  }
  const pending = rows.filter(
    (row) =>
      !row.name &&
      row.kind !== "global" &&
      row.kind !== "self" &&
      row.id !== "unscoped" &&
      /\d/.test(String(row.id).split(":").pop() || ""),
  );
  if (!pending.length) return;
  sessionStorage.setItem("alife-name-batch-shown", "1");
  $("#nameBatchIntro").textContent =
    "记忆里有 " + pending.length + " 个号码还没有当前称呼，要从聊天平台一次性查询吗？";
  $("#nameBatchStatus").textContent = "";
  $("#nameBatchGo").disabled = false;
  $("#nameBatch").showModal();
}
$("#nameBatchLater").onclick = () => $("#nameBatch").close();
$("#nameBatchNever").onclick = () => {
  localStorage.setItem("alife-name-batch", "off");
  $("#nameBatch").close();
};
let nameBatchRunning = false;
let nameBatchMode = "missing";
async function runNameBatch(mode) {
  nameBatchMode = mode === "all" ? "all" : "missing";
  const go = $("#nameBatchGo"),
    stop = $("#nameBatchStop");
  go.disabled = true;
  $("#nameBatchLater").disabled = true;
  $("#nameBatchNever").disabled = true;
  stop.classList.remove("hide");
  nameBatchRunning = true;
  let done = 0,
    updated = 0,
    skipped = 0,
    failed = 0,
    remaining = 0;
  const scope = nameBatchMode === "all" ? "全量" : "只补缺失";
  try {
    const pending = await api("/names/pending");
    const ids = (nameBatchMode === "all" ? pending.ids_all : pending.ids) || [];
    if (!ids.length) {
      $("#nameBatchStatus").textContent =
        nameBatchMode === "all" ? "没有可查询的号码。" : "没有需要补全的号码。";
      return;
    }
    for (let i = 0; i < ids.length && nameBatchRunning; i += 20) {
      $("#nameBatchStatus").textContent =
        "正在查询（" + scope + "）… 已处理 " + done + " / " + ids.length;
      const result = await api("/names/refresh-batch", {
        ids: ids.slice(i, i + 20),
        reason:
          nameBatchMode === "all"
            ? "批量确认当前QQ昵称（全量）"
            : "批量确认当前QQ昵称",
        mode: nameBatchMode,
      });
      done += Math.min(20, ids.length - i);
      updated += result.updated.length;
      skipped += (result.skipped || []).length;
      failed += result.failed.length;
      remaining = result.remaining;
    }
    $("#nameBatchStatus").textContent =
      "完成（" +
      scope +
      "）：补全 " +
      updated +
      " · 跳过（已有名字）" +
      skipped +
      " · 失败 " +
      failed +
      " · 还有 " +
      remaining +
      " 个未填";
    await loadNames();
    if (tab === "profiles") await loadFacts();
    toast("已更新 " + updated + " 个昵称");
  } finally {
    nameBatchRunning = false;
    go.disabled = false;
    $("#nameBatchLater").disabled = false;
    $("#nameBatchNever").disabled = false;
    stop.classList.add("hide");
  }
}
$("#nameBatchGo").onclick = () =>
  guard(() => {
    $("#nameBatchIntro").textContent = "正在从聊天平台批量确认当前称呼。";
    return runNameBatch("missing");
  });
$("#nameBatchManual").onclick = () =>
  guard(async () => {
    const pending = await api("/names/pending");
    $("#nameBatchAskText").textContent =
      "当前有 " +
      (pending.total || 0) +
      " 个号码还没有称呼；全库共 " +
      (pending.all_total || 0) +
      " 个可查询的号码。要拉取哪一批？";
    $("#nameBatchAsk").showModal();
  });
$("#nameBatchCancel").onclick = () => $("#nameBatchAsk").close();
function startManualNameBatch(mode) {
  $("#nameBatchAsk").close();
  $("#nameBatchIntro").textContent =
    mode === "all"
      ? "全量拉取：已有名字的也会用平台当前昵称更新，旧名保留在曾用名里。"
      : "只补没有名字的号码，已有名字的会跳过。";
  $("#nameBatchStatus").textContent = "";
  $("#nameBatchGo").disabled = false;
  $("#nameBatch").showModal();
  guard(() => runNameBatch(mode));
}
$("#nameBatchMissing").onclick = () => startManualNameBatch("missing");
$("#nameBatchAll").onclick = () => startManualNameBatch("all");
$("#nameBatchStop").onclick = () => {
  nameBatchRunning = false;
  $("#nameBatchStatus").textContent =
    "已停止；再次点击「一键拉取」或「批量拉取姓名」可继续。";
};
$("#namePrev").onclick = () =>
  guard(() => {
    nameOffset = Math.max(0, nameOffset - 100);
    return loadNames();
  });
$("#nameNext").onclick = () =>
  guard(() => {
    nameOffset += 100;
    return loadNames();
  });
$("#closeName").onclick = () => {
  $("#nameEditor").close();
  saveDraft();
};
$("#nameValue").oninput = saveDraft;
$("#nameReason").oninput = saveDraft;
$("#saveName").onclick = () =>
  guard(async () => {
    // ★ 2026-12-09（全量点击审计发现）：改名表单的「原因」留空 ⇒ 后端 422（reason 必填）
    //   ⇒ 用户以为"保存不了"✗。和事实编辑一致：默认给一句来源说明 ✓
    const reason = ($("#nameReason").value || "").trim() || "WebUI 人工校对";
    await api("/names", {
      entity_id: selectedName.id,
      name: ($("#nameValue").value || "").trim(),
      revision: selectedName.revision,
      reason,
    });
    $("#nameEditor").close();
    saveDraft();
    await loadNames();
    toast("称呼已更新，曾用名已保留");
  });
$("#lookupName").onclick = () =>
  guard(async () => {
    const b = $("#lookupName");
    b.disabled = true;
    try {
      openName(
        await api("/names/refresh", {
          entity_id: selectedName.lookup_id || selectedName.id,
        }),
      );
      await loadNames();
      toast("已从聊天平台更新");
    } finally {
      b.disabled = !selectedName.lookup_id;
    }
  });
guard(boot);

function renderVersions(kind, target, revision, versions) {
  const box = $("#versionList");
  if (!box) return;
  box.innerHTML = versions.length
    ? versions
        .map(
          (v) =>
            `<div class="task"><strong>${esc(v.reason || "修改")}</strong><small>${date(v.created)}</small><button data-version="${v.id}" data-vtarget="${esc(target)}" data-vrevision="${revision}" data-vkind="${kind}">恢复此版本</button></div>`,
        )
        .join("")
    : '<p class="muted">还没有历史版本</p>';
  $$("#versionList [data-version]").forEach(
    (b) =>
      (b.onclick = () =>
        guard(async () => {
          await api("/restore", {
            kind: b.dataset.vkind,
            target: b.dataset.vtarget,
            version_id: Number(b.dataset.version),
            revision: Number(b.dataset.vrevision),
          });
          toast("已恢复该版本");
          if (b.dataset.vkind === "record") await openRecord(b.dataset.vtarget);
          else await openFact({ id: b.dataset.vtarget });
        })),
  );
}

let profileData = null;

async function openProfile(entityId) {
  profileData = null; // ★ 先清空：GET /profile 404 时不能把**上一个实体**的旧数据
                      //   留在 profileData 里（「改名字」按钮会拿它去开名称弹窗 ✗）
  await ensureNames();                       // ★ 先把名字表补上 ✓ 关系行才显示人名 ✓
  const p = await api("/profile?entity_id=" + encodeURIComponent(entityId));
  profileData = p;
  const stats = p.stats || {};
  $("#profileTitle").textContent =
    (p.entity.name || p.entity.label || "实体") + " 的画像";
  $("#profileMeta").textContent =
    (p.entity.id === "self" || p.entity.id === "legacy:self" ? "我" : p.entity.id) +
    " · " +
    kindLabel(p.entity.kind) +
    " · 事实 " + (stats.facts || 0) +
    " · 关系 " + (stats.relations || 0) +
    " · 会话 " + (stats.sessions || 0) +
    (stats.last_active ? " · 最近活跃 " + date(stats.last_active) : "");
  $("#profileSummary").textContent =
    (p.summary || []).join(" · ") || "还没有画像要点";
  const groups = Object.entries(p.categories || {})
    .map(
      ([category, facts]) =>
        "<h3>" + esc(labels[category] || category) + "</h3>" +
        facts
          .map(
            (f) =>
              `<div class="task"><strong>${esc(f.content)}</strong><small>重要度 ${esc(String(f.importance))} · ${esc(f.sid)}${f.reason ? " · " + esc(f.reason) : ""}</small><button data-pf="${esc(f.id)}">编辑 / 恢复</button></div>`,
          )
          .join(""),
    )
    .join("");
  const relations = (p.relations || [])
    .map(
      (r) =>
        `<div class="task" title="${esc(r.subject)} → ${esc(r.object)}"><strong>${esc(nameOf(r.subject))} —${esc(r.predicate)}→ ${esc(nameOf(r.object))}</strong></div>`,
    )
    .join("");
  const names = (p.entity.history || [])
    .map(
      (h) =>
        `<div class="task"><strong>${esc(h.name)}</strong><small>${date(h.observed)} · ${esc(h.source)}</small>${h.name === p.entity.name ? "" : `<button data-pn="${esc(h.name)}">设为当前名</button>`}</div>`,
    )
    .join("");
  $("#profileBody").innerHTML =
    groups +
    "<h3>关系</h3>" +
    (relations || '<p class="muted">暂无关系连线</p>') +
    "<h3>名字历史</h3>" +
    (names || '<p class="muted">暂无名字记录</p>');
  $$("#profileBody [data-pf]").forEach(
    (b) =>
      (b.onclick = () =>
        guard(async () => {
          const fact = Object.values(p.categories || {})
            .flat()
            .find((f) => f.id === b.dataset.pf);
          $("#profileDialog").close();
          if (fact) await openFact(fact);
        })),
  );
  $$("#profileBody [data-pn]").forEach(
    (b) =>
      (b.onclick = () =>
        guard(async () => {
          await api("/names", {
            entity_id: p.entity.id,
            name: b.dataset.pn,
            revision: p.entity.revision,
            reason: "恢复到曾用名",
          });
          toast("已切换当前称呼");
          await openProfile(p.entity.id);
        })),
  );
  if (!$("#profileDialog").open) $("#profileDialog").showModal();
}
$("#closeProfile").onclick = () => $("#profileDialog").close();
$("#profileEditName").onclick = () =>
  guard(() => {
    if (!profileData) return;
    $("#profileDialog").close();
    openName({ ...profileData.entity, identity_note: "" });
  });

// 身份绑定面板的事件（委托 ✓ 面板是动态渲染的 ✓）
document.addEventListener("click", (ev) => {
  const t = ev.target;
  if (!(t instanceof HTMLElement) || t.tagName !== "BUTTON") return;
  // ★ 2026-10-10：改用 dataset（与 getAttribute 等价 ✓ 但静态审计 tools/web_audit.py
  //   只识别 dataset.* ⇒ 原来读得到、审计却报"写出无人读取" ✗ 属误报 ✓ 现修正 ✓）
  const impId = t.dataset.imp;
  if (impId) {
    const delta = Number(t.dataset.delta || 0);
    const card = t.closest(".card");
    const m = card && card.querySelector(".muted");
    const cur = m ? Number((m.textContent.match(/重要度 (\d+)/) || [])[1] || 5) : 5;
    const next = Math.max(1, Math.min(10, cur + delta));
    api("/edit", { kind: "fact", target: impId, patch: { importance: next }, reason: "WebUI 体检：调整重要度" })
      .then(() => {
        toast("重要度已改为 " + next);
        loadHealth();
      })
      .catch((e) => toast("修改失败：" + e.message));
    return;
  }
  const delId = t.getAttribute("data-del");
  if (delId) {
    api("/edit", { kind: "fact", target: delId, patch: { deleted: true }, reason: "WebUI 体检：删除事实" })
      .then(() => {
        toast("已移入回收站（可恢复）");
        loadHealth();
      })
      .catch((e) => toast("删除失败：" + e.message));
  }
});

/* ── 冷归档（P7）面板动作 ─────────────────────────────────────────────
   四个按钮对应 GET /cold?action=stats|preview|spill|restore
   · preview 只读 ✓ · spill/restore 未启用时后端会直接拒绝 ✓
   · 所有结果都写在 #coldMsg 里（不弹窗 ✓ 失败也只提示，不影响页面其它部分 ✓）
*/
async function coldAction(action) {
  const msg = $("#coldMsg");
  if (!msg) return;
  const mb = (n) => ((Number(n) || 0) / 1048576).toFixed(1);
  msg.textContent = "处理中…";
  try {
    const data = await api("/cold?action=" + action);
    if (action === "stats") {
      const s = data.stats || {};
      msg.textContent = data.enabled
        ? "冷归档：已启用 · 冷库 " + (s.records || 0) + " 条 / " + mb(s.bytes) + " MB"
        : "冷归档：未启用 —— 在「偏好设置」里打开「冷归档」即可启用";
    } else if (action === "preview") {
      msg.textContent = "可搬 " + (data.would_move || 0) + " 条，预计释放 " + mb(data.would_free_bytes) + " MB";
    } else if (action === "spill") {
      msg.textContent = data.ok
        ? "已搬 " + (data.moved || 0) + " 条，释放约 " + mb(data.bytes) + " MB"
        : "未执行：" + (data.error || "未知原因");
      if (data.ok && typeof loadTrash === "function") await loadTrash();
    } else if (action === "restore") {
      msg.textContent = data.ok ? "已取回 " + (data.restored || 0) + " 条" : "未执行：" + (data.error || "未知原因");
      if (data.ok && typeof loadTrash === "function") await loadTrash();
    }
  } catch (error) {
    msg.textContent = "请求失败：" + error.message;
  }
}

["coldStats", "coldPreview", "coldSpill", "coldRestore"].forEach((id) => {
  const el = document.getElementById(id);
  if (el) {
    el.addEventListener("click", () =>
      coldAction(id.replace("cold", "").toLowerCase()),
    );
  }
});
