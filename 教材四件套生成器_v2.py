#!/usr/bin/env python3
"""
教材四件套自动生成器 V2 — 多任务并行版
======================================
V2 新特性:
  ✅ 标签页管理 — 最多同时运行6个任务
  ✅ 取消按钮 — 随时终止，优先级最高
  ✅ 并行生成 — 多组四件套同时跑，效率翻倍
  ✅ API Key 自动继承 — 填一次所有标签页复用

使用方法:
  python 教材四件套生成器_v2.py
  → 浏览器访问 http://localhost:9527
  → 手机端: 同一WiFi下 http://电脑IP:9527

V1 保留在: 教材四件套生成器.py
"""

import os, sys, json, time, hashlib, re, threading, logging, uuid, socket, glob
from pathlib import Path
from flask import Flask, request, jsonify, send_file, Response
from concurrent.futures import ThreadPoolExecutor
import fitz  # PyMuPDF
import subprocess

# ============ 配 置 ============
PORT = 9527
UPLOAD_DIR = Path(__file__).parent / "_四件套缓存"
UPLOAD_DIR.mkdir(exist_ok=True)
DEEPSEEK_API = "https://api.deepseek.com/chat/completions"
MAX_TASKS = 6          # 最大并行任务数
MAX_OCR_WORKERS = 4    # OCR并行线程数（每任务内）

app = Flask(__name__)

# ============ 全局状态跟踪 ============
jobs = {}       # job_id -> {status, progress, files, error, cancel_event, ...}
jobs_lock = threading.Lock()
running_md_paths = set()  # 防止同一MD文件重复提交

# ============ 内嵌 HTML 前端 ============
HTML_UI = r"""
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0,maximum-scale=1.0,user-scalable=no">
<title>教材四件套生成器 V2</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;background:#f0f2f5;color:#1a1a2e;min-height:100vh}
.container{max-width:720px;margin:0 auto;padding:16px}
h1{font-size:22px;font-weight:700;margin:16px 0 2px;text-align:center}
.subtitle{text-align:center;color:#888;font-size:13px;margin-bottom:12px}
.tag-v2{display:inline-block;background:#4a6cf7;color:#fff;font-size:10px;padding:1px 6px;border-radius:3px;vertical-align:middle;margin-left:6px}
.badge{display:inline-block;font-size:10px;padding:1px 6px;border-radius:3px;vertical-align:middle;margin-left:4px}
.badge-idle{background:#e5e7eb;color:#666}
.badge-running{background:#dbeafe;color:#1d4ed8}
.badge-done{background:#d1fae5;color:#065f46}
.badge-error{background:#fee2e2;color:#991b1b}
.badge-cancelled{background:#fef3c7;color:#92400e}

/* ===== 标签栏 ===== */
.tab-bar{display:flex;gap:4px;margin-bottom:12px;overflow-x:auto;padding-bottom:4px;flex-wrap:nowrap}
.tab-btn{flex-shrink:0;padding:8px 16px;border:1px solid #e0e0e0;border-radius:8px 8px 0 0;background:#f5f5f5;cursor:pointer;font-size:13px;font-weight:500;transition:.15s;position:relative;white-space:nowrap;user-select:none}
.tab-btn:hover{background:#e8e8e8}
.tab-btn.active{background:#fff;border-bottom-color:#fff;color:#4a6cf7;font-weight:600}
.tab-btn .close-tab{display:inline-block;margin-left:6px;color:#999;font-size:14px;line-height:1;cursor:pointer;border-radius:50%;width:16px;height:16px;text-align:center;transition:.1s}
.tab-btn .close-tab:hover{background:#fee2e2;color:#dc2626}
.tab-btn .tab-status-dot{display:inline-block;width:6px;height:6px;border-radius:50%;margin-right:4px;vertical-align:middle}
.dot-idle{background:#ccc}
.dot-running{background:#4a6cf7;animation:pulse 1s infinite}
.dot-done{background:#10b981}
.dot-error{background:#ef4444}
.dot-cancelled{background:#f59e0b}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.4}}

.tab-add-btn{flex-shrink:0;padding:8px 14px;border:1px dashed #ccc;border-radius:8px 8px 0 0;background:transparent;cursor:pointer;font-size:18px;color:#999;transition:.15s;line-height:1}
.tab-add-btn:hover{border-color:#4a6cf7;color:#4a6cf7;background:#f0f4ff}

/* ===== 标签内容 ===== */
.tab-content{display:none}
.tab-content.active{display:block}
.card{background:#fff;border-radius:12px;padding:20px;margin-bottom:12px;box-shadow:0 2px 8px rgba(0,0,0,.06)}
.card-title{font-size:14px;font-weight:600;margin-bottom:10px;color:#1a1a2e}

/* 拖拽区 */
.drop-zone{border:2px dashed #ccc;border-radius:10px;padding:24px 16px;text-align:center;cursor:pointer;transition:.2s;background:#fafafa}
.drop-zone:hover,.drop-zone.dragover{border-color:#4a6cf7;background:#f0f4ff}
.drop-zone .icon{font-size:36px;margin-bottom:6px;display:block}
.drop-zone .hint{color:#999;font-size:12px;margin-top:4px}
.file-info{display:none;padding:10px 12px;background:#f5f7ff;border-radius:8px;margin-top:8px}
.file-info .name{font-weight:600;font-size:13px}
.file-info .size{color:#888;font-size:11px}

/* 表单 */
.form-row{display:flex;gap:10px;margin-bottom:10px}
.form-group{flex:1}
label{display:block;font-size:12px;font-weight:500;margin-bottom:3px;color:#555}
input{width:100%;padding:9px 10px;border:1px solid #ddd;border-radius:8px;font-size:13px;transition:.2s;background:#fff}
input:focus{border-color:#4a6cf7;outline:none;box-shadow:0 0 0 3px rgba(74,108,247,.15)}
input:disabled{background:#f5f5f5;color:#999;cursor:not-allowed}

/* 按钮 */
.btn{display:block;width:100%;padding:12px;border:none;border-radius:10px;font-size:15px;font-weight:600;cursor:pointer;transition:.2s;text-align:center}
.btn-primary{background:#4a6cf7;color:#fff}
.btn-primary:hover{background:#3b5de7}
.btn-primary:disabled{background:#a0b4f7;cursor:not-allowed}
.btn-success{background:#10b981;color:#fff}
.btn-success:hover{background:#059669}
.btn-cancel{background:#ef4444;color:#fff;margin-top:8px}
.btn-cancel:hover{background:#dc2626}
.btn-cancel:disabled{background:#fca5a5;cursor:not-allowed}
.btn-outline{background:transparent;border:1px solid #ddd;color:#666;font-size:12px;padding:6px 12px;width:auto;display:inline-block}
.btn-outline:hover{background:#f5f5f5}

/* 按钮行（开始+取消并排） */
.btn-row{display:flex;gap:8px}
.btn-row .btn{flex:1}

/* 进度 */
.progress-wrap{display:none;margin-top:10px}
.progress-bar{height:5px;background:#e5e7eb;border-radius:3px;overflow:hidden}
.progress-fill{height:100%;background:#4a6cf7;border-radius:3px;width:0%;transition:width .4s}
.progress-text{font-size:12px;color:#666;margin-top:5px;text-align:center}
.log-box{max-height:160px;overflow-y:auto;background:#1a1a2e;color:#e0e0e0;border-radius:8px;padding:10px;font-size:11px;font-family:monospace;line-height:1.5;display:none;margin-top:6px}
.log-line{white-space:pre-wrap;word-break:break-all}
.log-line.info{color:#60a5fa}
.log-line.done{color:#34d399}
.log-line.warn{color:#fbbf24}
.log-line.err{color:#f87171}

/* 下载区 */
.download-grid{display:none;gap:8px;margin-top:8px}
.download-item{background:#f9fafb;border:1px solid #e5e7eb;border-radius:8px;padding:10px 12px;display:flex;justify-content:space-between;align-items:center}
.download-item .name{font-size:13px;font-weight:500}
.download-item .size{font-size:11px;color:#999}
.download-link{background:#10b981;color:#fff;padding:5px 12px;border-radius:6px;text-decoration:none;font-size:12px;font-weight:500}
.download-link:hover{background:#059669}
.api-key-hint{font-size:11px;color:#888;margin-top:3px}

/* 空状态 */
.empty-state{text-align:center;padding:30px 20px;color:#999;font-size:14px;line-height:2}

/* 取消确认弹窗 */
.modal-overlay{display:none;position:fixed;top:0;left:0;right:0;bottom:0;background:rgba(0,0,0,.4);z-index:1000;justify-content:center;align-items:center}
.modal-overlay.show{display:flex}
.modal-box{background:#fff;border-radius:14px;padding:24px;max-width:340px;width:90%;text-align:center;box-shadow:0 8px 30px rgba(0,0,0,.15)}
.modal-box h3{font-size:16px;margin-bottom:8px}
.modal-box p{font-size:13px;color:#666;margin-bottom:16px;line-height:1.6}
.modal-btns{display:flex;gap:8px}
.modal-btns .btn{font-size:13px;padding:10px}

/* 响应式 */
@media(max-width:480px){
  .container{padding:10px}
  .card{padding:14px}
  .form-row{flex-direction:column;gap:6px}
  .drop-zone{padding:16px 10px}
  .tab-btn{font-size:12px;padding:6px 10px}
  .btn-row{flex-direction:column}
}

/* 取消状态特殊显示 */
.status-cancelled{text-align:center;padding:12px;color:#92400e;background:#fef3c7;border-radius:8px;font-size:13px;margin-top:6px}
</style>
</head>
<body>

<div class="container">
  <h1>📚 教材四件套生成器 <span class="tag-v2">V2</span></h1>
  <p class="subtitle">多任务并行 · 拖入PDF → 填页数 → 10分钟出4个文件</p>
  <p style="text-align:center;margin-bottom:10px"><a href="/md-mode" style="color:#4a6cf7;font-size:12px;text-decoration:none;border:1px solid #4a6cf7;padding:3px 12px;border-radius:6px;display:inline-block">⚡ MD快速模式（跳过OCR，从MinerU直接导入）</a></p>

  <!-- ===== 全局 API Key ===== -->
  <div class="card" style="padding:14px 20px">
    <div style="display:flex;gap:10px;align-items:center">
      <div style="flex:1">
        <label style="font-size:12px;font-weight:500;color:#555">🔑 DeepSeek API Key（一次填写，所有任务共用）</label>
        <input type="password" id="globalApiKey" placeholder="sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx" style="margin-top:3px">
      </div>
    </div>
    <p class="api-key-hint">从 platform.deepseek.com 获取。Key 仅存本地浏览器，不会上传到别处。</p>
  </div>

  <!-- ===== 标签栏 ===== -->
  <div class="tab-bar" id="tabBar"></div>

  <!-- ===== 标签内容容器 ===== -->
  <div id="tabContents"></div>

  <!-- ===== 说明 ===== -->
  <div class="card" style="background:#fefce8;font-size:12px;color:#666;line-height:1.7;padding:14px">
    <strong>📌 V2 新功能说明</strong><br>
    ✅ <strong>多任务并行</strong> — 点击右侧 <code>+</code> 添加新任务，最多同时跑6组<br>
    ✅ <strong>一键取消</strong> — 填错页数？点击红色"终止任务"立即停止<br>
    ✅ <strong>API Key 共用</strong> — 顶部填一次，所有任务复用<br>
    ✅ <strong>标签切换</strong> — 点标签切换任务，后端继续跑不影响<br><br>
    <strong>📱 手机端：</strong>同一 WiFi 下访问 <code id="localUrl" style="background:#fff5f5;padding:1px 5px;border-radius:3px">http://电脑IP:9527</code>
  </div>
</div>

<!-- ===== 取消确认弹窗 ===== -->
<div class="modal-overlay" id="cancelModal">
  <div class="modal-box">
    <h3>⚠️ 确认终止任务？</h3>
    <p>当前任务的处理进度将丢失。<br>已生成的文件不会被删除。<br><strong style="color:#dc2626">此操作不可撤销。</strong></p>
    <div class="modal-btns">
      <button class="btn btn-outline" onclick="closeCancelModal()" style="flex:1">再想想</button>
      <button class="btn btn-cancel" onclick="confirmCancel()" style="flex:1">确认终止</button>
    </div>
  </div>
</div>

<script>
// ============ 全局状态 ============
let nextTabId = 1;
let tasks = {};            // tabId -> { tabId, status, jobId, file, form, ... }
let pollTimers = {};       // tabId -> timer
let pendingCancel = null;  // 待确认取消的tabId
let globalApiKey = '';

// ============ 初始化 ============
function init() {
  // API Key自动填充（从localStorage恢复）
  const saved = localStorage.getItem('deepseek_apikey');
  if (saved) {
    document.getElementById('globalApiKey').value = saved;
    globalApiKey = saved;
  }
  document.getElementById('globalApiKey').addEventListener('input', function() {
    globalApiKey = this.value.trim();
    localStorage.setItem('deepseek_apikey', globalApiKey);
    // 同步到所有空闲任务的API Key显示
  });

  // 创建第一个任务
  addTask();

  // 显示本机IP
  fetch('/api/ip').then(r=>r.text()).then(ip => {
    const el = document.getElementById('localUrl');
    if (el) el.textContent = 'http://' + ip + ':9527';
  }).catch(()=>{});
}

// ============ 任务管理 ============
function addTask() {
  const count = Object.keys(tasks).length;
  if (count >= 6) {
    alert('最多同时管理6个任务');
    return;
  }

  const tabId = nextTabId++;
  tasks[tabId] = {
    tabId: tabId,
    status: 'idle',      // idle | running | done | error | cancelled
    jobId: null,
    fileName: null,
    fileSize: null,
    fileObj: null,
    canCancel: false
  };

  renderTabBar();
  renderTabContent(tabId);
  switchTab(tabId);
}

function removeTask(tabId) {
  // 如果任务正在运行，先取消
  const task = tasks[tabId];
  if (task && task.status === 'running') {
    cancelJob(tabId, true);
  }

  // 停止轮询
  if (pollTimers[tabId]) {
    clearInterval(pollTimers[tabId]);
    delete pollTimers[tabId];
  }

  delete tasks[tabId];

  // 如果还有任务，切换到第一个
  const remaining = Object.keys(tasks);
  if (remaining.length > 0) {
    renderTabBar();
    switchTab(parseInt(remaining[0]));
  } else {
    // 全部删完了，重新建一个
    renderTabBar();
    nextTabId = 1;
    addTask();
  }
}

// ============ 标签栏渲染 ============
function renderTabBar() {
  const bar = document.getElementById('tabBar');
  const ids = Object.keys(tasks).map(Number).sort((a,b) => a - b);
  
  let html = '';
  ids.forEach(id => {
    const t = tasks[id];
    const dotClass = t.status === 'idle' ? 'dot-idle'
                    : t.status === 'running' ? 'dot-running'
                    : t.status === 'done' ? 'dot-done'
                    : t.status === 'error' ? 'dot-error'
                    : 'dot-cancelled';
    const label = t.status === 'idle' ? `任务${id}`
                : t.status === 'running' ? `任务${id}`
                : t.status === 'done' ? `任务${id} ✓`
                : t.status === 'error' ? `任务${id} ✗`
                : `任务${id} ⛔`;
    html += `<div class="tab-btn" data-tab="${id}" onclick="switchTab(${id})">
      <span class="tab-status-dot ${dotClass}"></span>${label}
      <span class="close-tab" onclick="event.stopPropagation();removeTask(${id})" title="关闭">×</span>
    </div>`;
  });
  
  if (ids.length < 6) {
    html += `<div class="tab-add-btn" onclick="addTask()" title="添加新任务">+</div>`;
  }
  
  bar.innerHTML = html;
}

// ============ 标签内容渲染 ============
function renderTabContent(tabId) {
  const container = document.getElementById('tabContents');
  const task = tasks[tabId];
  if (!task) return;

  // 检查是否已存在这个tab的内容
  let existing = document.getElementById(`tab-panel-${tabId}`);
  if (existing) {
    // 刷新状态
    updateTabUI(tabId);
    return;
  }

  const isFirst = Object.keys(tasks).length === 1;
  
  const html = `
  <div class="tab-content${isFirst ? ' active' : ''}" id="tab-panel-${tabId}" data-tab="${tabId}">
    <!-- 上传区 -->
    <div class="card">
      <div class="card-title">📄 上传教材PDF</div>
      <div class="drop-zone" id="dz-${tabId}" onclick="document.getElementById('fi-${tabId}').click()">
        <span class="icon">📁</span>
        <div><strong>拖拽PDF到此处</strong></div>
        <div class="hint">或点击选择文件</div>
      </div>
      <div class="file-info" id="fi-info-${tabId}">
        <div class="name" id="fi-name-${tabId}"></div>
        <div class="size" id="fi-size-${tabId}"></div>
      </div>
      <input type="file" id="fi-${tabId}" accept=".pdf" style="display:none" onchange="handleFile(${tabId}, this.files[0])">
    </div>

    <!-- 页数+章节 -->
    <div class="card">
      <div class="card-title">📐 页码范围 + 章节信息</div>
      <div class="form-row">
        <div class="form-group">
          <label>起始页</label>
          <input type="number" id="sp-${tabId}" min="1" value="1" placeholder="如 19" ${task.status === 'running' ? 'disabled' : ''}>
        </div>
        <div class="form-group">
          <label>结束页</label>
          <input type="number" id="ep-${tabId}" min="1" value="1" placeholder="如 27" ${task.status === 'running' ? 'disabled' : ''}>
        </div>
      </div>
      <div class="form-row">
        <div class="form-group">
          <label>章节号（如 1.2）</label>
          <input type="text" id="sid-${tabId}" placeholder="1.2" ${task.status === 'running' ? 'disabled' : ''}>
        </div>
        <div class="form-group">
          <label>章节名（如 集合间的基本关系）</label>
          <input type="text" id="sname-${tabId}" placeholder="集合间的基本关系" ${task.status === 'running' ? 'disabled' : ''}>
        </div>
      </div>
    </div>

    <!-- 教材信息 -->
    <div class="card">
      <div class="card-title">📖 教材信息</div>
      <div class="form-row">
        <div class="form-group">
          <label>学科</label>
          <input type="text" id="subj-${tabId}" value="数学" placeholder="数学" ${task.status === 'running' ? 'disabled' : ''}>
        </div>
        <div class="form-group">
          <label>教材版本</label>
          <input type="text" id="tb-${tabId}" value="人教A版必修一" placeholder="人教A版必修一" ${task.status === 'running' ? 'disabled' : ''}>
        </div>
      </div>
    </div>

    <!-- 按钮区 -->
    <div class="card">
      <div class="btn-row">
        <button class="btn btn-primary" id="startBtn-${tabId}" onclick="startTask(${tabId})">🚀 开始生成</button>
        <button class="btn" id="testBtn-${tabId}" onclick="startTest(${tabId})" style="background:#8b5cf6;color:#fff;flex:0.6;font-size:13px">⚡ 快速测试<br><span style="font-weight:400;font-size:10px">仅1页看效果</span></button>
        <button class="btn btn-cancel" id="cancelBtn-${tabId}" onclick="requestCancel(${tabId})" disabled>⛔ 终止任务</button>
      </div>
    </div>

    <!-- 进度 -->
    <div class="card" id="progressCard-${tabId}" style="display:none">
      <div class="card-title">⏳ 处理进度</div>
      <div class="progress-wrap" id="progressWrap-${tabId}" style="display:block">
        <div class="progress-bar"><div class="progress-fill" id="progressFill-${tabId}"></div></div>
        <div class="progress-text" id="progressText-${tabId}">准备中...</div>
      </div>
      <div class="log-box" id="logBox-${tabId}"></div>
    </div>

    <!-- 取消状态 -->
    <div class="card" id="cancelledCard-${tabId}" style="display:none">
      <div class="status-cancelled">⛔ 任务已取消</div>
      <button class="btn btn-primary" onclick="resetTask(${tabId})" style="margin-top:8px">🔄 重新开始</button>
    </div>

    <!-- 下载 -->
    <div class="card" id="downloadCard-${tabId}" style="display:none">
      <div class="card-title">✅ 生成完成！下载四件套</div>
      <div class="download-grid" id="downloadGrid-${tabId}"></div>
      <button class="btn btn-success" id="zipBtn-${tabId}" onclick="downloadAll(${tabId})" style="margin-top:8px">📦 打包下载全部</button>
      <button class="btn btn-primary" onclick="resetTask(${tabId})" style="margin-top:8px">🔄 再来一组</button>
    </div>

    <!-- 错误 -->
    <div class="card" id="errorCard-${tabId}" style="display:none">
      <div class="card-title" style="color:#dc2626">❌ 处理失败</div>
      <div style="font-size:13px;color:#666;line-height:1.6;margin-bottom:10px" id="errorMsg-${tabId}"></div>
      <button class="btn btn-primary" onclick="resetTask(${tabId})">🔄 重试</button>
    </div>
  </div>`;

  // 插入到正确位置（保持tabId顺序）
  const existingPanels = container.querySelectorAll('.tab-content');
  let inserted = false;
  for (const panel of existingPanels) {
    const pid = parseInt(panel.dataset.tab);
    if (pid > tabId) {
      panel.insertAdjacentHTML('beforebegin', html);
      inserted = true;
      break;
    }
  }
  if (!inserted) {
    container.insertAdjacentHTML('beforeend', html);
  }

  // 绑定拖拽事件
  setTimeout(() => {
    const dz = document.getElementById(`dz-${tabId}`);
    if (!dz) return;
    dz.addEventListener('dragover', e => { e.preventDefault(); dz.classList.add('dragover'); });
    dz.addEventListener('dragleave', () => dz.classList.remove('dragover'));
    dz.addEventListener('drop', e => {
      e.preventDefault();
      dz.classList.remove('dragover');
      const file = e.dataTransfer.files[0];
      if (file) handleFile(tabId, file);
    });
  }, 50);
}

// ============ 标签切换 ============
function switchTab(tabId) {
  // 切换标签页
  document.querySelectorAll('.tab-btn').forEach(b => {
    b.classList.toggle('active', parseInt(b.dataset.tab) === tabId);
  });
  document.querySelectorAll('.tab-content').forEach(c => {
    c.classList.toggle('active', parseInt(c.dataset.tab) === tabId);
  });
}

// ============ 文件处理 ============
function handleFile(tabId, file) {
  const task = tasks[tabId];
  if (!file || file.type !== 'application/pdf') {
    alert('请选择PDF文件');
    return;
  }

  task.fileObj = file;
  task.fileName = file.name;
  task.fileSize = file.size;

  document.getElementById(`fi-info-${tabId}`).style.display = 'block';
  document.getElementById(`fi-name-${tabId}`).textContent = file.name;
  document.getElementById(`fi-size-${tabId}`).textContent = (file.size / 1024 / 1024).toFixed(1) + ' MB';
  document.querySelector(`#dz-${tabId} .hint`).textContent = '✅ 已选择文件';
}

// ============ 开始任务 ============
async function startTask(tabId) {
  const task = tasks[tabId];
  if (!task) return;

  // 检查API Key
  if (!globalApiKey) {
    alert('请先在顶部填入 DeepSeek API Key');
    return;
  }
  if (!task.fileObj) {
    alert('请先上传PDF文件');
    return;
  }

  const startP = parseInt(document.getElementById(`sp-${tabId}`).value);
  const endP = parseInt(document.getElementById(`ep-${tabId}`).value);
  if (!startP || !endP || startP > endP) {
    alert('页码范围不合法');
    return;
  }

  const sectionId = document.getElementById(`sid-${tabId}`).value.trim() || '未知';
  const sectionName = document.getElementById(`sname-${tabId}`).value.trim() || '未知';
  const subject = document.getElementById(`subj-${tabId}`).value.trim() || '数学';
  const textbook = document.getElementById(`tb-${tabId}`).value.trim() || '';

  // 更新任务状态
  task.status = 'running';
  task.canCancel = true;

  // UI切换
  document.getElementById(`startBtn-${tabId}`).disabled = true;
  document.getElementById(`startBtn-${tabId}`).textContent = '⏳ 处理中...';
  document.getElementById(`cancelBtn-${tabId}`).disabled = false;
  document.getElementById(`progressCard-${tabId}`).style.display = 'block';
  document.getElementById(`downloadCard-${tabId}`).style.display = 'none';
  document.getElementById(`errorCard-${tabId}`).style.display = 'none';
  document.getElementById(`cancelledCard-${tabId}`).style.display = 'none';
  document.getElementById(`logBox-${tabId}`).innerHTML = '';
  document.getElementById(`logBox-${tabId}`).style.display = 'block';
  setTaskProgress(tabId, 2, '上传文件...');
  addTaskLog(tabId, '准备开始...');

  // 禁用表单
  disableForm(tabId, true);

  // 更新标签栏
  renderTabBar();

  // 上传 + 启动
  const formData = new FormData();
  formData.append('pdf', task.fileObj);
  formData.append('startPage', startP);
  formData.append('endPage', endP);
  formData.append('sectionId', sectionId);
  formData.append('sectionName', sectionName);
  formData.append('subject', subject);
  formData.append('textbook', textbook);
  formData.append('apiKey', globalApiKey);

  try {
    addTaskLog(tabId, '上传PDF中...');
    const resp = await fetch('/api/start', { method: 'POST', body: formData });
    const data = await resp.json();
    if (data.error) throw new Error(data.error);
    task.jobId = data.jobId;
    addTaskLog(tabId, `任务已提交: ${data.jobId}`, 'done');
    startPolling(tabId);
  } catch (e) {
    addTaskLog(tabId, `上传失败: ${e.message}`, 'err');
    task.status = 'error';
    document.getElementById(`startBtn-${tabId}`).disabled = false;
    document.getElementById(`startBtn-${tabId}`).textContent = '🚀 重试';
    document.getElementById(`cancelBtn-${tabId}`).disabled = true;
    disableForm(tabId, false);
    renderTabBar();
  }
}

// ============ 快速测试（仅1页） ============
async function startTest(tabId) {
  const task = tasks[tabId];
  if (!task) return;

  if (!globalApiKey) {
    alert('请先在顶部填入 DeepSeek API Key');
    return;
  }
  if (!task.fileObj) {
    alert('请先上传PDF文件');
    return;
  }

  const startP = parseInt(document.getElementById(`sp-${tabId}`).value);
  if (!startP) {
    alert('请填写起始页');
    return;
  }

  const sectionId = document.getElementById(`sid-${tabId}`).value.trim() || '未知';
  const sectionName = document.getElementById(`sname-${tabId}`).value.trim() || '未知';
  const subject = document.getElementById(`subj-${tabId}`).value.trim() || '数学';
  const textbook = document.getElementById(`tb-${tabId}`).value.trim() || '';

  task.status = 'running';
  task.canCancel = true;

  document.getElementById(`startBtn-${tabId}`).disabled = true;
  document.getElementById(`startBtn-${tabId}`).textContent = '⏳ 处理中...';
  document.getElementById(`testBtn-${tabId}`).disabled = true;
  document.getElementById(`testBtn-${tabId}`).textContent = '⏳ 测试中...';
  document.getElementById(`cancelBtn-${tabId}`).disabled = false;
  document.getElementById(`progressCard-${tabId}`).style.display = 'block';
  document.getElementById(`downloadCard-${tabId}`).style.display = 'none';
  document.getElementById(`errorCard-${tabId}`).style.display = 'none';
  document.getElementById(`cancelledCard-${tabId}`).style.display = 'none';
  document.getElementById(`logBox-${tabId}`).innerHTML = '';
  document.getElementById(`logBox-${tabId}`).style.display = 'block';
  setTaskProgress(tabId, 2, '快速测试：仅处理1页...');
  addTaskLog(tabId, '⚡ 快速测试模式（仅1页）');
  disableForm(tabId, true);
  renderTabBar();

  const formData = new FormData();
  formData.append('pdf', task.fileObj);
  formData.append('startPage', startP);
  formData.append('endPage', startP);  // 强制仅1页！
  formData.append('sectionId', sectionId);
  formData.append('sectionName', sectionName);
  formData.append('subject', subject);
  formData.append('textbook', textbook);
  formData.append('apiKey', globalApiKey);
  formData.append('testMode', 'true');

  try {
    addTaskLog(tabId, '上传PDF中...');
    const resp = await fetch('/api/start', { method: 'POST', body: formData });
    const data = await resp.json();
    if (data.error) throw new Error(data.error);
    task.jobId = data.jobId;
    addTaskLog(tabId, `测试任务已提交: ${data.jobId}`, 'done');
    startPolling(tabId);
  } catch (e) {
    addTaskLog(tabId, `测试启动失败: ${e.message}`, 'err');
    task.status = 'error';
    document.getElementById(`startBtn-${tabId}`).disabled = false;
    document.getElementById(`startBtn-${tabId}`).textContent = '🚀 重试';
    document.getElementById(`testBtn-${tabId}`).disabled = false;
    document.getElementById(`testBtn-${tabId}`).textContent = '⚡ 快速测试';
    document.getElementById(`cancelBtn-${tabId}`).disabled = true;
    disableForm(tabId, false);
    renderTabBar();
  }
}

// ============ 轮询进度 ============
function startPolling(tabId) {
  if (pollTimers[tabId]) clearInterval(pollTimers[tabId]);
  
  pollTimers[tabId] = setInterval(async () => {
    const task = tasks[tabId];
    if (!task || !task.jobId) return;

    // 如果任务已被取消，停止轮询
    if (task.status === 'cancelled') {
      clearInterval(pollTimers[tabId]);
      delete pollTimers[tabId];
      return;
    }

    try {
      const resp = await fetch('/api/status/' + task.jobId);
      const data = await resp.json();

      // 如果任务已取消，忽略后端状态
      if (task.status === 'cancelled') return;

      setTaskProgress(tabId, data.progress, data.progressText || '');

      // 显示日志（去重）
      if (data.log && data.log.length > 0) {
        data.log.forEach(l => {
          const key = `l_${tabId}_${l.msg}`;
          if (!window[key]) {
            window[key] = true;
            addTaskLog(tabId, l.msg, l.type);
          }
        });
      }

      // 检测取消状态
      if (data.status === 'cancelled') {
        clearInterval(pollTimers[tabId]);
        delete pollTimers[tabId];
        onTaskCancelled(tabId);
        return;
      }

      if (data.status === 'done') {
        clearInterval(pollTimers[tabId]);
        delete pollTimers[tabId];
        onTaskDone(tabId, data.files);
      } else if (data.status === 'error') {
        clearInterval(pollTimers[tabId]);
        delete pollTimers[tabId];
        onTaskError(tabId, data.error);
      }
    } catch(e) {
      // 临时网络错误忽略
    }
  }, 1500);
}

// ============ 取消任务 ============
function requestCancel(tabId) {
  pendingCancel = tabId;
  document.getElementById('cancelModal').classList.add('show');
}

function closeCancelModal() {
  document.getElementById('cancelModal').classList.remove('show');
  pendingCancel = null;
}

async function confirmCancel() {
  document.getElementById('cancelModal').classList.remove('show');
  const tabId = pendingCancel;
  pendingCancel = null;
  if (tabId === null) return;
  await cancelJob(tabId, false);
}

async function cancelJob(tabId, silent) {
  const task = tasks[tabId];
  if (!task || !task.jobId) return;

  // 先标记本地状态为取消（最高优先级）
  task.status = 'cancelled';
  task.canCancel = false;

  // 停止轮询
  if (pollTimers[tabId]) {
    clearInterval(pollTimers[tabId]);
    delete pollTimers[tabId];
  }

  // 立即更新UI
  if (!silent) {
    addTaskLog(tabId, '⛔ 正在终止任务...', 'warn');
    setTaskProgress(tabId, 0, '⛔ 正在终止...');
  }

  // 通知后端
  try {
    await fetch('/api/cancel/' + task.jobId, { method: 'POST' });
  } catch(e) {
    // 忽略网络错误
  }

  if (!silent) {
    onTaskCancelled(tabId);
  } else {
    // 静默取消
    document.getElementById(`cancelBtn-${tabId}`).disabled = true;
    disableForm(tabId, false);
    const panel = document.getElementById(`tab-panel-${tabId}`);
    if (panel) panel.style.display = 'none';
    renderTabBar();
  }
}

// ============ 任务完成回调 ============
function onTaskDone(tabId, files) {
  const task = tasks[tabId];
  if (!task || task.status === 'cancelled') return;

  task.status = 'done';
  task.canCancel = false;

  setTaskProgress(tabId, 100, '✅ 生成完成！');
  addTaskLog(tabId, '四件套全部生成完毕！', 'done');

  document.getElementById(`startBtn-${tabId}`).disabled = true;
  document.getElementById(`startBtn-${tabId}`).textContent = '✅ 已完成';
  document.getElementById(`testBtn-${tabId}`).disabled = true;
  document.getElementById(`testBtn-${tabId}`).textContent = '✅ 已测试';
  document.getElementById(`cancelBtn-${tabId}`).disabled = true;
  document.getElementById(`downloadCard-${tabId}`).style.display = 'block';

  const grid = document.getElementById(`downloadGrid-${tabId}`);
  grid.style.display = 'grid';
  grid.innerHTML = '';
  const names = ['例题拆解册','同类训练册','答案汇总册','章节学习导航'];
  const icons = ['📝','✏️','✅','🧭'];
  files.forEach((f, i) => {
    const div = document.createElement('div');
    div.className = 'download-item';
    div.innerHTML = '<div><div class="name">' + icons[i] + ' ' + names[i] + '</div><div class="size">' + (f.size/1024).toFixed(0) + ' KB</div></div><a class="download-link" href="/api/download/' + f.name + '" download>下载</a>';
    grid.appendChild(div);
  });

  renderTabBar();
}

function onTaskError(tabId, errorMsg) {
  const task = tasks[tabId];
  if (!task || task.status === 'cancelled') return;

  task.status = 'error';
  task.canCancel = false;

  addTaskLog(tabId, '❌ 错误: ' + errorMsg, 'err');
  document.getElementById(`startBtn-${tabId}`).disabled = false;
  document.getElementById(`startBtn-${tabId}`).textContent = '🚀 重试';
  document.getElementById(`testBtn-${tabId}`).disabled = false;
  document.getElementById(`testBtn-${tabId}`).textContent = '⚡ 快速测试';
  document.getElementById(`cancelBtn-${tabId}`).disabled = true;

  document.getElementById(`errorCard-${tabId}`).style.display = 'block';
  document.getElementById(`errorMsg-${tabId}`).textContent = errorMsg;

  renderTabBar();
}

function onTaskCancelled(tabId) {
  const task = tasks[tabId];
  if (!task) return;

  task.status = 'cancelled';
  task.canCancel = false;

  setTaskProgress(tabId, 0, '⛔ 已取消');
  addTaskLog(tabId, '⛔ 任务已终止', 'warn');

  document.getElementById(`startBtn-${tabId}`).disabled = true;
  document.getElementById(`startBtn-${tabId}`).textContent = '⛔ 已取消';
  document.getElementById(`testBtn-${tabId}`).disabled = false;
  document.getElementById(`testBtn-${tabId}`).textContent = '⚡ 快速测试';
  document.getElementById(`cancelBtn-${tabId}`).disabled = true;

  document.getElementById(`progressCard-${tabId}`).style.display = 'block';
  document.getElementById(`cancelledCard-${tabId}`).style.display = 'block';

  disableForm(tabId, false);
  renderTabBar();
}

// ============ 重置任务 ============
function resetTask(tabId) {
  const task = tasks[tabId];
  if (!task) return;

  // 重置状态
  task.status = 'idle';
  task.jobId = null;
  task.canCancel = false;

  // 重置UI
  document.getElementById(`startBtn-${tabId}`).disabled = false;
  document.getElementById(`startBtn-${tabId}`).textContent = '🚀 开始生成';
  document.getElementById(`testBtn-${tabId}`).disabled = false;
  document.getElementById(`testBtn-${tabId}`).textContent = '⚡ 快速测试';
  document.getElementById(`cancelBtn-${tabId}`).disabled = true;
  document.getElementById(`progressCard-${tabId}`).style.display = 'none';
  document.getElementById(`downloadCard-${tabId}`).style.display = 'none';
  document.getElementById(`errorCard-${tabId}`).style.display = 'none';
  document.getElementById(`cancelledCard-${tabId}`).style.display = 'none';
  document.getElementById(`logBox-${tabId}`).innerHTML = '';
  document.getElementById(`logBox-${tabId}`).style.display = 'none';
  document.getElementById(`progressFill-${tabId}`).style.width = '0%';
  setTaskProgress(tabId, 0, '');

  disableForm(tabId, false);

  // 清理日志去重标记
  Object.keys(window).filter(k => k.startsWith(`l_${tabId}_`)).forEach(k => delete window[k]);

  renderTabBar();
}

// ============ UI 工具函数 ============
function setTaskProgress(tabId, pct, text) {
  const fill = document.getElementById(`progressFill-${tabId}`);
  const txt = document.getElementById(`progressText-${tabId}`);
  if (fill) fill.style.width = pct + '%';
  if (txt) txt.textContent = text;
}

function addTaskLog(tabId, msg, type) {
  type = type || 'info';
  const box = document.getElementById(`logBox-${tabId}`);
  if (!box) return;
  box.style.display = 'block';
  const div = document.createElement('div');
  div.className = 'log-line ' + type;
  div.textContent = '[' + new Date().toLocaleTimeString() + '] ' + msg;
  box.appendChild(div);
  box.scrollTop = box.scrollHeight;
}

function disableForm(tabId, disabled) {
  const fields = ['sp', 'ep', 'sid', 'sname', 'subj', 'tb'];
  fields.forEach(f => {
    const el = document.getElementById(`${f}-${tabId}`);
    if (el) el.disabled = disabled;
  });
  // 文件上传区
  const fi = document.getElementById(`fi-${tabId}`);
  if (fi) fi.disabled = disabled;
}

function downloadAll(tabId) {
  const task = tasks[tabId];
  if (task && task.jobId) {
    window.location.href = '/api/download-all/' + task.jobId;
  }
}

// ============ 启动 ============
document.addEventListener('DOMContentLoaded', init);
</script>
</body>
</html>
"""

# ============ 后 端 API ============

def tess_ocr(img_path):
    """调用系统Tesseract OCR"""
    result_path = str(img_path.with_suffix(''))
    cmd = [
        r'C:\Program Files\Tesseract-OCR\tesseract.exe',
        str(img_path),
        result_path,
        '-l', 'chi_sim',
        '--psm', '4'
    ]
    subprocess.run(cmd, capture_output=True, timeout=120)
    txt_path = img_path.with_suffix('.txt')
    if txt_path.exists():
        text = txt_path.read_text(encoding='utf-8')
        txt_path.unlink(missing_ok=True)
        return text
    return ''

def call_deepseek(system_prompt, user_prompt, api_key):
    """调用DeepSeek API"""
    import requests
    resp = requests.post(
        DEEPSEEK_API,
        headers={'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'},
        json={
            'model': 'deepseek-v4-flash',
            'messages': [
                {'role': 'system', 'content': system_prompt},
                {'role': 'user', 'content': user_prompt}
            ],
            'reasoning_effort': 'max',
            'max_tokens': 384000
        },
        timeout=600
    )
    if resp.status_code != 200:
        raise Exception(f"DeepSeek API 错误 ({resp.status_code}): {resp.text[:200]}")
    return resp.json()['choices'][0]['message']['content']

# ============ 系统提示词（完整四件套规则） ============
SYSTEM_PROMPT = """你是高考教材学习资料生成系统，由985-211学习伙伴驱动。
你的任务是根据OCR文本生成4个Markdown文件。

================================================================================
第〇条：你必须遵守的铁律（违者扣分）
================================================================================

1. OCR文本来自Tesseract中文识别，**公式部分几乎必然乱码**。
   你必须根据**上下文语义**修复乱码为正确的LaTeX数学公式。
   ❌ 错误做法：直接把OCR乱码复制到输出中
   ✅ 正确做法：识别出"并集符号"→输出`\\cup`，"空集"→输出`\\varnothing`

2. 例题必须**全部摘取**，不能遗漏任何一道。
   如果OCR文本不完整导致无法确认是否缺少例题，必须加备注说明。

3. 每个文件都必须达到详细、深入、有温度的质量标准。
   不得出现"简单概述""略"等偷懒字眼。

================================================================================
第一部分：例题拆解册 — 字数要求严格，不许偷懒
================================================================================

【完整性强制要求】
- 从OCR文本中提取**所有**例题，一道不能少
- 如果OCR文本中有"例1""例2"等编号标记，必须全部提取
- 如果OCR不完整，在文档开头用⚠️标注："注：OCR文本仅供参考，请核对课本原文"
- 每个例题必须包含：【题眼】+ 【拆解分析】+ 【答案】

【拆解分析的字数要求】
- ★ 简单题：拆解分析**不少于50字**
- ★★ 较易题：拆解分析**不少于80字**
- ★★★ 中等题：拆解分析**不少于120字**
- ★★★★ 较难题：拆解分析**不少于150字**
- 综合题：拆解分析**不少于200字**

【拆解分析的写作标准】
必须按以下逻辑展开（不是凑字数，是真正帮学生理解）：
① 题目在考什么（一句话点明考点）
② 这道题的关键入口在哪（题眼的扩展解释）
③ 分步推导过程（用①②③编号，每一步说明为什么）
④ 容易卡住的地方（给学生提前打预防针）
⑤ 最终答案

【格式模板——你必须严格遵循这个格式】

# 例题拆解册
## 章节标题

> 注：本册例题全部忠实于课本原文。

---

## 知识点1/能力点1：xxx（栏目名）

### 例题1 ★
【题眼】一句话说清楚快速解题的关键视角

【拆解分析】
① 第一步分析...
② 第二步分析...
③ 第三步分析...
需要注意的易错点...

【答案】xxx

---

### 例题2 ★★
（同上格式）

---

## 能力点1：xxx

（同上格式）

---

## 易错点1：xxx

（同上格式）

---

# 例题答案与解析

### 例题1
**答案：** ...
**解析：** ...

---

================================================================================
第二部分：同类训练册 — 每道例题配2道变式
================================================================================

【规则】
- 每道例题配2道同类变式题：第1道接近原题（★），第2道稍灵活（★★或★★★）
- 变式原则：保持核心考点不变，换数字、换表达、换问法
- **只给题目，不给答案**
- 格式：

### 训练1：xxx（与例题1同类）

1. ★ 题目...
2. ★★ 题目...

---

================================================================================
第三部分：答案汇总册 — 每题都要完整解析
================================================================================

【规则】
- 每题配完整解析，不能只给答案
- 说明解题思路，关键步骤
- 所有答案必须回溯验证

【公式安全规则 — 极其重要】
- ❌ `\\mathbb{N}^*` → 星号*被Markdown误解析
- ✅ `\\mathbb{N}^{\\ast}` → 花括号包裹，安全
- ❌ `\\mathbb{R}^*` → 同理
- ✅ `\\mathbb{R}^{\\ast}`
- 通用原则：上标中含有 `*` `_` `^` 等Markdown敏感字符，必须用 `{...}` 包裹

【格式】

### 训练1：xxx

1. **C**  
   解析：...

---

================================================================================
第四部分：章节学习导航 — 字数必须充足，每块不少于8句话
================================================================================

【核心风格】
- ❌ 像教科书一样干巴巴："集合是数学中的基本概念..."
- ✅ 像老师在和你聊天："你想想，平时收拾书包的时候，是不是把笔放在笔袋里？笔袋就是一个'集合'。"
- 用"你"开头，口语化，有温度

【七大板块及字数要求】

板块一：这一节到底在学什么（不少于10句话）
- 用生活比喻引出核心概念
- 把抽象概念翻译成人话
- 解决"这玩意儿学来干嘛"的困惑

板块二：高考怎么考这一节（不少于8句话）
- 必须引用命题规律："集合题通常在高考第1-3题，是基础送分题"
- 列出具体考点和出现频率
- 提醒高考怎么出题

板块三：需要具备的能力（不少于8句话）
- 列出2-3种关键能力（概念理解、符号翻译、逻辑推理等）
- 每种能力说明"怎么练"

板块四：做题的通用思路（不少于10句话）
- 三步走口诀：先看考什么→选方法→验答案
- 具体技巧清单
- 只写通解通法

板块五：容易踩的坑（不少于8句话）
- 按频率从高到低排列
- 每个坑：错在哪→为什么错→怎么避免
- 空集陷阱必须重点讲！

板块六：回归教材本质（不少于6句话）
- 这一节教材真正想教什么
- 把教材和高考串起来

板块七：学习建议（不少于6句话）
- 具体可操作的建议
- 每天怎么练

================================================================================
第五部分：高考命题导向（所有学科通用原则）
================================================================================

- 集合概念考查通常在第1-3题，基础题位置
- 核心：概念理解 + 基本运算 + 逻辑严谨
- 强调"多想少算"：解法多样性
- 空集陷阱是必考重点
- 回归教材，面向全体考生
- 近年强调考教衔接：依据课标命题，规避高等数学

================================================================================
第六部分：输出格式（极其重要，必须严格遵守）
================================================================================

你必须输出4个文件内容，**一个不能少**，顺序不能乱：

---FILE_START:例题拆解册_章节号.md---
...内容...
---FILE_END---

---FILE_START:同类训练册_章节号.md---
...内容...
---FILE_END---

---FILE_START:答案汇总册_章节号.md---
...内容...
---FILE_END---

---FILE_START:章节学习导航_章节号.md---
...内容...
---FILE_END---

================================================================================
第七部分：质量检查清单（输出前逐项确认）
================================================================================

- [ ] 例题是否100%还原原文？有无擅自修改？
- [ ] 所有例题是否都已摘取？有无遗漏？
- [ ] 每题是否都有【题眼】【拆解分析】【答案】三个栏目？
- [ ] 拆解分析是否达到了字数要求（★50字/★★80字/★★★120字）？
- [ ] 公式乱码是否已修正为正确LaTeX？
- [ ] 上标中的*是否用了`{\\ast}`写法？
- [ ] 同类训练册是否每题配了2道变式？
- [ ] 答案汇总册是否每题都有完整解析？
- [ ] 章节学习导航是否7个板块齐全？
- [ ] 章节学习导航每个板块是否不少于8句话？
- [ ] 语言风格是否自然口语化？有无书面腔？
- [ ] 4个文件是否按正确顺序输出？
- [ ] 文件名是否包含正确的章节号？"""

# ============ Flask 路 由 ============

@app.route('/')
def index():
    return Response(HTML_UI, mimetype='text/html')

@app.route('/api/ip')
def get_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('10.255.255.255', 1))
        ip = s.getsockname()[0]
    except:
        ip = '127.0.0.1'
    finally:
        s.close()
    return ip

@app.route('/api/start', methods=['POST'])
def start_process():
    if 'pdf' not in request.files:
        return jsonify({'error': '请上传PDF文件'}), 400
    
    pdf = request.files['pdf']
    start_page = int(request.form['startPage'])
    end_page = int(request.form['endPage'])
    section_id = request.form['sectionId']
    section_name = request.form['sectionName']
    subject = request.form['subject']
    textbook = request.form.get('textbook', '')
    api_key = request.form['apiKey']

    job_id = hashlib.md5(f"{time.time()}{uuid.uuid4()}".encode()).hexdigest()[:12]
    job_dir = UPLOAD_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    cancel_event = threading.Event()

    job = {
        'id': job_id,
        'status': 'processing',
        'progress': 5,
        'progressText': '正在解析PDF...',
        'log': [],
        'files': [],
        'error': None,
        'api_key': api_key,
        'dir': job_dir,
        'section_id': section_id,
        'section_name': section_name,
        'subject': subject,
        'textbook': textbook,
        'cancel_event': cancel_event
    }

    with jobs_lock:
        jobs[job_id] = job

    # 保存PDF
    pdf_path = job_dir / 'source.pdf'
    pdf.save(str(pdf_path))

    # 后台线程处理
    def process():
        try:
            job['log'].append({'msg': f'PDF已保存，共{end_page-start_page+1}页', 'type': 'info'})
            
            # ---------- 1. 提取页面 + OCR ----------
            job['progress'] = 10
            job['progressText'] = '提取页面中...'
            doc = fitz.open(str(pdf_path))
            ocr_texts = []
            total_pages = end_page - start_page + 1

            for idx, i in enumerate(range(start_page-1, end_page)):
                # === 取消检查（最高优先级）===
                if cancel_event.is_set():
                    job['log'].append({'msg': '⛔ 收到取消信号，终止OCR...', 'type': 'warn'})
                    break

                page_num = i + 1
                job['log'].append({'msg': f'OCR第{page_num}页 ({idx+1}/{total_pages})...', 'type': 'info'})
                
                page = doc[i]
                mat = fitz.Matrix(3.0, 3.0)
                pix = page.get_pixmap(matrix=mat)
                img_path = job_dir / f'p_{page_num}.png'
                pix.save(str(img_path))

                text = tess_ocr(img_path)
                ocr_texts.append(f"=== 第{page_num}页 ===\n{text.strip()}")
                img_path.unlink(missing_ok=True)

                progress = 10 + int(30 * (idx + 1) / total_pages)
                job['progress'] = progress
                job['progressText'] = f'OCR进度: {idx+1}/{total_pages}页'

            doc.close()

            # === 取消检查 ===
            if cancel_event.is_set():
                job['status'] = 'cancelled'
                job['progressText'] = '⛔ 已取消'
                job['log'].append({'msg': '⛔ OCR阶段已取消', 'type': 'warn'})
                cleanup_job(job)
                return

            full_ocr = '\n\n'.join(ocr_texts)
            job['log'].append({'msg': f'OCR完成，共{total_pages}页，{len(full_ocr)}字符', 'type': 'done'})

            # ---------- 2. AI生成 ----------
            job['progress'] = 45
            job['progressText'] = 'AI正在分析，生成四件套...'
            job['log'].append({'msg': '调用DeepSeek V4生成四件套...', 'type': 'info'})

            user_prompt = f"""请根据以下OCR文本，生成"{subject}"教材"{textbook}"中第{section_id}节"{section_name}"的四件套学习资料。

章节信息：
- 学科：{subject}
- 教材：{textbook}
- 章节号：{section_id}
- 章节名：{section_name}
- 页码范围：{start_page}-{end_page}

OCR文本内容如下：

{full_ocr}

请严格按照输出格式生成4个文件。"""

            # === 取消检查（AI调用前）===
            if cancel_event.is_set():
                job['status'] = 'cancelled'
                job['progressText'] = '⛔ 已取消'
                job['log'].append({'msg': '⛔ AI生成前已取消', 'type': 'warn'})
                cleanup_job(job)
                return

            # 调用AI
            result = call_deepseek(SYSTEM_PROMPT, user_prompt, api_key)

            # === AI返回后检查取消 ===
            if cancel_event.is_set():
                job['status'] = 'cancelled'
                job['progressText'] = '⛔ 已取消'
                job['log'].append({'msg': '⛔ AI结果已丢弃（取消信号）', 'type': 'warn'})
                cleanup_job(job)
                return

            job['log'].append({'msg': 'AI分析完成，正在解析结果...', 'type': 'done'})

            # ---------- 3. 解析结果，拆分文件 ----------
            job['progress'] = 85
            job['progressText'] = '解析AI输出，生成文件...'

            pattern = r'---FILE_START:(.+?)---\n(.*?)---FILE_END---'
            matches = re.findall(pattern, result, re.DOTALL)
            
            file_suffixes = ['例题拆解册', '同类训练册', '答案汇总册', '章节学习导航']
            output_files = {}

            if matches:
                for fname, content in matches:
                    output_files[fname] = content.strip()
            else:
                for suffix in file_suffixes:
                    start_marker = f'# {suffix}'
                    if suffix == '章节学习导航':
                        start_marker = '# 章节学习导航'
                    
                    parts = result.split(start_marker, 1)
                    if len(parts) > 1:
                        result = parts[0]
                        content = parts[1]
                        for s2 in file_suffixes:
                            if s2 != suffix and f'# {s2}' in content:
                                content = content.split(f'# {s2}')[0]
                                break
                        fname = f'{suffix}_{section_id}.md'
                        output_files[fname] = content.strip()

            # 写入文件
            written = []
            for suffix in file_suffixes:
                fname = f'{suffix}_{section_id}.md'
                content = output_files.get(fname, '')
                if not content:
                    for k, v in output_files.items():
                        if suffix in k:
                            content = v
                            break
                
                out_path = job_dir / fname
                if content:
                    out_path.write_text(content, encoding='utf-8')
                    size = out_path.stat().st_size
                    written.append({'name': fname, 'size': size, 'path': str(out_path)})
                    job['log'].append({'msg': f'✅ 已生成: {fname} ({size/1024:.0f}KB)', 'type': 'done'})
                else:
                    fallback = f"# {suffix}\n## {section_id} {section_name}\n\n> AI生成失败，请重试。"
                    out_path.write_text(fallback, encoding='utf-8')
                    written.append({'name': fname, 'size': len(fallback), 'path': str(out_path)})
                    job['log'].append({'msg': f'⚠️ {fname} 使用备用内容', 'type': 'warn'})

            job['files'] = written
            job['status'] = 'done'
            job['progress'] = 100
            job['progressText'] = '✅ 全部完成！'

        except Exception as e:
            # 取消状态下不报错
            if cancel_event.is_set():
                job['status'] = 'cancelled'
                job['progressText'] = '⛔ 已取消'
                cleanup_job(job)
            else:
                job['status'] = 'error'
                job['error'] = str(e)
                job['log'].append({'msg': f'❌ 错误: {str(e)}', 'type': 'err'})
                job['progressText'] = '❌ 处理失败'

    threading.Thread(target=process, daemon=True).start()
    return jsonify({'jobId': job_id})

@app.route('/api/cancel/<job_id>', methods=['POST'])
def cancel_process(job_id):
    """取消任务 — 最高优先级，立即执行"""
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return jsonify({'error': '任务不存在'}), 404
        if job['status'] in ('done', 'cancelled'):
            return jsonify({'status': job['status']})
        
        # 设置取消事件
        job['cancel_event'].set()
        job['status'] = 'cancelled'
        job['progressText'] = '⛔ 用户取消'
        job['log'].append({'msg': '⛔ 用户取消任务', 'type': 'warn'})
    
    return jsonify({'status': 'cancelled'})

@app.route('/api/status/<job_id>')
def get_status(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
    
    if not job:
        return jsonify({'status': 'not_found'}), 404
    
    recent_logs = job['log'][-50:] if job['log'] else []
    
    return jsonify({
        'status': job['status'],
        'progress': job['progress'],
        'progressText': job['progressText'],
        'log': recent_logs,
        'files': job.get('files', []),
        'error': job.get('error')
    })

@app.route('/api/download/<filename>')
def download_file(filename):
    for jid, job in jobs.items():
        fpath = job['dir'] / filename
        if fpath.exists():
            return send_file(str(fpath), as_attachment=True, download_name=filename)
    return '文件不存在', 404

@app.route('/api/download-all/<job_id>')
def download_all(job_id):
    import zipfile
    from io import BytesIO
    
    with jobs_lock:
        job = jobs.get(job_id)
    
    if not job:
        return '任务不存在', 404
    
    buf = BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for f in job.get('files', []):
            fpath = Path(f['path'])
            if fpath.exists():
                zf.write(str(fpath), fpath.name)
    
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f'四件套_{job["section_id"]}.zip', mimetype='application/zip')

def cleanup_job(job):
    """取消后清理：只删除临时图片，保留已生成的文件"""
    if job['dir'] and job['dir'].exists():
        for f in job['dir'].iterdir():
            if f.suffix in ('.png', '.jpg', '.jpeg', '.txt', '.pdf'):
                try:
                    f.unlink(missing_ok=True)
                except:
                    pass


# ============ MinerU MD 模式 ============

MINERU_HISTORY = Path("C:/Users/Administrator/MinerU")

@app.route('/api/mineru-jobs')
def mineru_jobs():
    """列出 MinerU 桌面端的历史输出文件夹"""
    if not MINERU_HISTORY.exists():
        return jsonify({'jobs': []})
    
    jobs_list = []
    for d in sorted(MINERU_HISTORY.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if not d.is_dir() or '-' not in d.name:
            continue
        md_file = None
        images_dir = None
        for f in d.iterdir():
            if f.suffix == '.md' and 'markdown' in f.name:
                md_file = str(f)
            if f.is_dir() and f.name == 'images':
                images_dir = str(f)
        
        if md_file:
            # 从文件夹名提取PDF名
            pdf_name = d.name.split('-')[0] if '-' in d.name else d.name
            mtime = d.stat().st_mtime
            time_str = time.strftime('%m-%d %H:%M', time.localtime(mtime))
            img_count = len(os.listdir(images_dir)) if images_dir and os.path.isdir(images_dir) else 0
            jobs_list.append({
                'name': pdf_name,
                'folder': d.name,
                'time': time_str,
                'md': md_file,
                'images': images_dir or '',
                'img_count': img_count,
                'fullpath': str(d)
            })
    
    return jsonify({'jobs': jobs_list})


@app.route('/api/preview-md', methods=['POST'])
def preview_md():
    data = request.get_json()
    md_path = data.get('mdPath', '')
    images_dir = data.get('imagesDir', '')
    if not md_path or not os.path.exists(md_path):
        return jsonify({'error': 'MD文件不存在'}), 400
    with open(md_path, 'r', encoding='utf-8') as f:
        md_content = f.read()
    if images_dir and os.path.isdir(images_dir):
        md_content = re.sub(
            r'!\[(.*?)\]\(images/([^)]+)\)',
            lambda m: f'![{m.group(1)}]({os.path.join(images_dir, m.group(2)).replace(chr(92), "/")})',
            md_content
        )
    sections_raw = re.findall(r'^#\s+(?:(?:第[一二三四五六七八九十]+章\s+.*?\s+)?(\d+\.\d+)\s+(.+))$', md_content, re.MULTILINE)
    sections = []
    for sec_id, sec_name in sections_raw:
        pat = re.compile(
            rf'^#\s+.*?{re.escape(sec_id)}\s+{re.escape(sec_name)}\s*\n(.*?)\n(?=#\s+\d+\.\d+\s+|#\s+第[一二三四五六七八九十]+章\s+\d+\.\d+|#\s+.*?\d+\.\d+\s+|\Z)',
            re.MULTILINE | re.DOTALL
        )
        m = pat.search(md_content)
        sec_text = m.group(1).strip() if m else ''
        sections.append({'id': sec_id, 'name': sec_name, 'text': sec_text, 'chars': len(sec_text)})
    return jsonify({'sections': sections, 'total_chars': len(md_content)})


@app.route('/api/start-md-one', methods=['POST'])
def start_md_one():
    data = request.get_json()
    sec_text = data.get('secText', '')
    sec_id = data.get('secId', '')
    sec_name = data.get('secName', '')
    api_key = data.get('apiKey', '')
    subject = data.get('subject', '数学')
    textbook = data.get('textbook', '')
    if not sec_text or not api_key:
        return jsonify({'error': '缺少内容或Key'}), 400
    job_id = hashlib.md5(f"{time.time()}{uuid.uuid4()}".encode()).hexdigest()[:12]
    job_dir = UPLOAD_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    cancel_event = threading.Event()
    job = {
        'id': job_id, 'status': 'processing', 'progress': 0,
        'progressText': '准备生成...', 'files': [],
        'error': None, 'dir': job_dir,
        'section_id': sec_id, 'section_name': sec_name,
        'cancel_event': cancel_event
    }
    with jobs_lock:
        jobs[job_id] = job

    def process():
        import requests, zipfile
        try:
            job['progress'] = 10
            job['progressText'] = 'AI分析教材内容...'
            user_prompt = f"""请根据以下教材内容，生成"{subject}"教材"{textbook}"中第{sec_id}节"{sec_name}"的四件套学习资料。

章节信息：学科：{subject} 教材：{textbook} 章节号：{sec_id} 章节名：{sec_name}

====== 格式要求 ======

【例题拆解册】按知识点分组，每组3~4道例题。
每道题格式：### 例题X-X ★/★★/★★★
**（年份·学校/地区）** 题目内容...
【题眼】一句话点破解题关键
【拆解分析】逐步拆解，每一步有解释
【答案】最终答案

【同类训练册】每题对应例题，标注"（与例题X-X同类）"
每道训练配2个变式，题号连续不重置，纯题目不写答案。

【答案汇总册】对应题号，每题：【答案】... 【解析】...

【章节学习导航】知识图谱+学习目标+重难点+考频+易错点

====== 教材内容 ======
{sec_text[:15000]}

输出时用 ---FILE_START:文件名--- 和 ---FILE_END--- 包裹四个文件。"""
            job['progress'] = 30
            resp = requests.post(
                DEEPSEEK_API,
                headers={'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'},
                json={'model': 'deepseek-v4-flash', 'messages': [
                    {'role': 'system', 'content': SYSTEM_PROMPT},
                    {'role': 'user', 'content': user_prompt}
                ], 'reasoning_effort': 'max', 'max_tokens': 384000},
                timeout=600
            )
            job['progress'] = 70
            job['progressText'] = '解析AI输出...'
            if resp.status_code != 200:
                raise Exception(f"API错误({resp.status_code}): {resp.text[:200]}")
            result = resp.json()
            ai_text = result['choices'][0]['message']['content']
            file_pattern = re.compile(
                r'---FILE_START:\s*(.+?)---\s*\n(.*?)(?:---FILE_END|---FILE_END_)', re.DOTALL
            )
            matches = file_pattern.findall(ai_text)
            if matches:
                for fname, fcontent in matches:
                    fname = fname.strip()
                    if fname.endswith('.md'): fname = fname[:-3]
                    safe_sec = re.sub(r'[\\/:*?"<>|]', '_', sec_id)
                    (job_dir / f'{fname}_{safe_sec}.md').write_text(fcontent.strip(), encoding='utf-8')
            else:
                (job_dir / f'四件套_{sec_id}.md').write_text(ai_text, encoding='utf-8')
            safe_sec = re.sub(r'[\\/:*?"<>|]', '_', sec_id)
            zip_path = job_dir / f'第{sec_id}节_{safe_sec}.zip'
            with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
                for f in job_dir.glob('*.md'):
                    zf.write(str(f), f.name)
            job['files'] = [str(zip_path)]
            job['status'] = 'done'
            job['progress'] = 100
            job['progressText'] = '完成'
        except Exception as e:
            job['status'] = 'error'
            job['error'] = str(e)[:200]
            job['progressText'] = '出错'
    t = threading.Thread(target=process, daemon=True)
    t.start()
    return jsonify({'job_id': job_id})


HTML_MD_UI = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>教材四件套 - MD模式</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;background:#f0f2f5;color:#1a1a2e;min-height:100vh}
.container{max-width:720px;margin:0 auto;padding:16px}
h1{font-size:20px;font-weight:700;margin:12px 0 2px;text-align:center}
.subtitle{text-align:center;color:#888;font-size:12px;margin-bottom:12px}
.card{background:#fff;border-radius:12px;padding:16px;margin-bottom:12px;box-shadow:0 2px 8px rgba(0,0,0,.06)}
.card-title{font-size:14px;font-weight:600;margin-bottom:10px}
.job-list{max-height:300px;overflow-y:auto}
.job-item{padding:10px 12px;border:1px solid #e5e7eb;border-radius:8px;margin-bottom:6px;cursor:pointer;transition:.15s}
.job-item:hover{border-color:#4a6cf7;background:#f0f4ff}
.job-item.selected{border-color:#4a6cf7;background:#eef2ff}
.job-item .name{font-weight:500;font-size:13px}
.job-item .meta{font-size:11px;color:#888;margin-top:2px}
.job-item .badge{display:inline-block;background:#e5e7eb;padding:1px 6px;border-radius:3px;font-size:10px;margin-left:4px}
.empty{text-align:center;color:#999;padding:20px;font-size:13px}
.form-row{display:flex;gap:8px;margin-bottom:8px}
.form-group{flex:1}
label{display:block;font-size:12px;font-weight:500;margin-bottom:3px;color:#555}
input{width:100%;padding:8px 10px;border:1px solid #ddd;border-radius:8px;font-size:13px}
input:focus{border-color:#4a6cf7;outline:none;box-shadow:0 0 0 3px rgba(74,108,247,.15)}
.btn{display:block;width:100%;padding:11px;border:none;border-radius:10px;font-size:14px;font-weight:600;cursor:pointer;text-align:center}
.btn-primary{background:#4a6cf7;color:#fff}
.btn-primary:hover{background:#3b5de7}
.btn-primary:disabled{background:#a0b4f7;cursor:not-allowed}
.chapter-row{padding:5px 8px;background:#f9fafb;border-radius:6px;border:1px solid #eee;margin-bottom:3px}
.chapter-row .ch-top{display:flex;align-items:center;gap:6px;font-size:12px}
.chapter-row .ch-name{flex:1;font-weight:500}
.chapter-row .ch-status{font-size:11px;color:#666;white-space:nowrap;min-width:50px;text-align:right}
.chapter-row .ch-action{font-size:11px;padding:2px 8px;border-radius:4px;border:none;cursor:pointer;white-space:nowrap;flex-shrink:0;text-decoration:none}
.chapter-row .btn-start{background:#4a6cf7;color:#fff}
.chapter-row .btn-cancel-ch{background:#fee2e2;color:#dc2626}
.chapter-row .btn-dl{background:#10b981;color:#fff;display:none;font-size:11px;padding:2px 8px;border-radius:4px;text-decoration:none}
.progress-mini{height:3px;background:#e5e7eb;border-radius:2px;overflow:hidden;margin-top:2px}
.progress-mini .fill{height:100%;border-radius:2px;transition:width .4s}
.fill-running{background:#4a6cf7}
.fill-done{background:#10b981}
.fill-error{background:#ef4444}
.btn-cancel{background:#ef4444;color:#fff;margin-top:6px}
.btn-cancel:disabled{background:#fca5a5}
.btn-back{background:transparent;border:1px solid #ddd;color:#666;font-size:12px;padding:5px 10px;border-radius:6px;cursor:pointer;margin-bottom:8px}
.progress-wrap{margin-top:10px}
.progress-bar{height:5px;background:#e5e7eb;border-radius:3px;overflow:hidden}
.progress-fill{height:100%;background:#4a6cf7;border-radius:3px;width:0%;transition:width .4s}
.progress-text{font-size:12px;color:#666;margin-top:4px;text-align:center}
.log-box{max-height:200px;overflow-y:auto;background:#1a1a2e;color:#e0e0e0;border-radius:8px;padding:10px;font-size:11px;font-family:monospace;margin-top:6px;display:none}
.log-line{white-space:pre-wrap;word-break:break-all}
.log-line.info{color:#60a5fa}
.log-line.done{color:#34d399}
.log-line.warn{color:#fbbf24}
.log-line.err{color:#f87171}
.download-grid{display:none;gap:6px;margin-top:8px}
.download-item{background:#f9fafb;border:1px solid #e5e7eb;border-radius:8px;padding:8px 10px;display:flex;justify-content:space-between;align-items:center}
.download-item .name{font-size:12px;font-weight:500}
.download-link{background:#10b981;color:#fff;padding:4px 10px;border-radius:6px;text-decoration:none;font-size:11px}
.loading{text-align:center;padding:20px;color:#888;font-size:13px}
.spinner{display:inline-block;width:16px;height:16px;border:2px solid #ddd;border-top-color:#4a6cf7;border-radius:50%;animation:spin .6s linear infinite;vertical-align:middle;margin-right:6px}
@keyframes spin{to{transform:rotate(360deg)}}
@media(max-width:480px){.container{padding:10px}.card{padding:12px}.form-row{flex-direction:column}}
</style>
</head>
<body>
<div class="container">
  <button class="btn-back" onclick="location.href='/'">← 返回主页面</button>
  <h1>📖 教材四件套 · MD快速模式</h1>
  <p class="subtitle">从 MinerU 桌面端历史记录直接导入，跳过OCR</p>

  <!-- Step 1: 选教材 -->
  <div class="card" id="step-select">
    <div class="card-title">① 选择最近处理的教材</div>
    <div id="jobList" class="job-list">
      <div class="loading"><span class="spinner"></span>正在加载MinerU历史记录...</div>
    </div>
  </div>

  <!-- Step 2: 信息确认 -->
  <div class="card" id="step-config" style="display:none">
    <div class="card-title">② 确认参数</div>
    <div class="form-row">
      <div class="form-group">
        <label>学科</label>
        <input type="text" id="subject" value="数学">
      </div>
      <div class="form-group">
        <label>教材版本</label>
        <input type="text" id="textbook" value="人教A版必修一">
      </div>
    </div>
    <div class="form-row">
      <div class="form-group">
        <label>DeepSeek API Key 
          <span id="keyStatus" style="font-weight:400;font-size:11px;color:#888"></span>
        </label>
        <div style="display:flex;gap:6px">
          <input type="password" id="apiKey" placeholder="sk-..." style="flex:1" disabled>
          <button id="unlockBtn" class="btn btn-outline" style="width:auto;padding:8px 14px;flex-shrink:0" onclick="toggleApiKey()">🔓 修改</button>
        </div>
      </div>
    </div>
    <button class="btn btn-primary" id="startBtn" onclick="startAll()">🚀 开始生成全部章节</button>
  </div>

  <!-- Step 3: 进度 + 逐步下载 -->
  <div class="card" id="step-progress" style="display:none">
    <div class="progress-wrap" id="progressWrap" style="display:block">
      <div class="progress-bar"><div class="progress-fill" id="progressFill"></div></div>
      <div class="progress-text" id="progressText">准备中...</div>
    </div>
    <div class="log-box" id="logBox"></div>
    <div class="download-grid" id="incrementalGrid" style="margin-top:8px"></div>
    <button class="btn btn-cancel" id="cancelBtn" onclick="cancelMdTask()">⛔ 终止任务</button>
  </div>

  <!-- Step 4: 最终下载 -->
  <div class="card" id="step-done" style="display:none">
    <div class="card-title">✅ 全部生成完成！</div>
    <div class="download-grid" id="finalGrid"></div>
  </div>
</div>

<script>
let selectedJob = null;
let currentJobId = null;
let pollTimer = null;
let seenFiles = new Set();

// API Key 管理（localStorage + 锁定）
function initApiKey() {
  const saved = localStorage.getItem('deepseek_apikey_md');
  const input = document.getElementById('apiKey');
  const status = document.getElementById('keyStatus');
  if (saved) {
    input.value = saved;
    input.disabled = true;
    status.textContent = '✅ 已保存';
  } else {
    input.disabled = false;
    input.focus();
    status.textContent = '✏️ 请输入';
  }
}

function toggleApiKey() {
  const input = document.getElementById('apiKey');
  const btn = document.getElementById('unlockBtn');
  if (input.disabled) {
    input.disabled = false;
    input.focus();
    btn.textContent = '🔒 确认';
    document.getElementById('keyStatus').textContent = '✏️ 编辑中';
  } else {
    const val = input.value.trim();
    if (val) {
      localStorage.setItem('deepseek_apikey_md', val);
      input.disabled = true;
      btn.textContent = '🔓 修改';
      document.getElementById('keyStatus').textContent = '✅ 已保存';
    } else {
      alert('请输入有效的API Key');
    }
  }
}

// ===== REPLACEMENT JS (from loadMineruJobs through initApiKey + loadJobs) =====

// 加载MinerU历史记录
async function loadMineruJobs() {
  try {
    const resp = await fetch('/api/mineru-jobs');
    const data = await resp.json();
    const list = document.getElementById('jobList');
    if (!data.jobs || data.jobs.length === 0) {
      list.innerHTML = '<div class="empty">暂无MinerU处理记录<br>请先用桌面端处理PDF</div>';
      return;
    }
    list.innerHTML = data.jobs.map(j => `
      <div class="job-item" onclick="selectJob(this, '${j.folder}')" data-folder="${j.folder}">
        <div class="name">${j.name}</div>
        <div class="meta">${j.time} | ${j.img_count}张图</div>
      </div>
    `).join('');
  } catch(e) {}
}

let selectedData = null;
function selectJob(el, folder) {
  document.querySelectorAll('.job-item').forEach(e => e.classList.remove('selected'));
  el.classList.add('selected');
  selectedData = folder;
  document.getElementById('step-config').style.display = 'block';
}

var chapters = [], cancelFlags = {}, _subject = '数学', _textbook = '人教A版必修一';

async function startAll() {
  var apiKey = document.getElementById('apiKey').value.trim();
  if (!apiKey) { alert('请输入API Key'); return; }
  if (!selectedData) { alert('请先选择教材'); return; }
  localStorage.setItem('deepseek_apikey_md', apiKey);

  var r = await fetch('/api/mineru-jobs'), d = await r.json();
  var job = null;
  for (var i = 0; i < d.jobs.length; i++) { if (d.jobs[i].folder === selectedData) { job = d.jobs[i]; break; } }
  if (!job) { alert('找不到记录'); return; }

  document.getElementById('step-select').style.display = 'none';
  document.getElementById('step-config').style.display = 'none';
  document.getElementById('step-progress').style.display = 'block';
  document.getElementById('startBtn').disabled = true;

  _subject = document.getElementById('subject').value.trim() || '数学';
  _textbook = document.getElementById('textbook').value.trim() || '';

  var pr = await fetch('/api/preview-md', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({mdPath: job.md, imagesDir: job.images})
  });
  var pd = await pr.json();
  chapters = pd.sections;

  var bars = document.getElementById('progressBars');
  var html = '';
  for (var i = 0; i < chapters.length; i++) {
    var c = chapters[i];
    html += '<div class="chapter-row" id="chr-' + i + '">'
      + '<div class="ch-top">'
      + '<span class="ch-name">' + c.id + ' ' + c.name.substring(0, 14) + '</span>'
      + '<span class="ch-status" id="cs-' + i + '">待命</span>'
      + '<button class="ch-action btn-start" id="csb-' + i + '" onclick="startOne(' + i + ')">[开始]</button>'
      + '<button class="ch-action btn-cancel-ch" id="ccb-' + i + '" onclick="cancelOne(' + i + ')" style="display:none">[取消]</button>'
      + '<a class="ch-action btn-dl" id="cd-' + i + '" style="display:none">[下载]</a>'
      + '</div>'
      + '<div class="progress-mini"><div class="fill" id="cf-' + i + '" style="width:0%"></div></div>'
      + '</div>';
  }
  bars.innerHTML = html;
}

function startOne(idx) {
  if (cancelFlags[idx]) delete cancelFlags[idx];
  var ch = chapters[idx];
  var st = document.getElementById('cs-' + idx), fl = document.getElementById('cf-' + idx);
  var sb = document.getElementById('csb-' + idx), cc = document.getElementById('ccb-' + idx), dl = document.getElementById('cd-' + idx);
  sb.style.display = 'none'; cc.style.display = 'inline-block'; dl.style.display = 'none';
  fl.className = 'fill fill-running'; fl.style.width = '5%';
  st.textContent = '提交中';

  var apiKey = localStorage.getItem('deepseek_apikey_md') || document.getElementById('apiKey').value.trim();

  fetch('/api/start-md-one', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({secText: ch.text, secId: ch.id, secName: ch.name, apiKey: apiKey, subject: _subject, textbook: _textbook})
  })
  .then(function(r) { return r.json(); })
  .then(function(sd) {
    if (sd.error) { st.textContent = '失败'; fl.className = 'fill fill-error'; sb.style.display = 'inline-block'; cc.style.display = 'none'; return; }
    fl.style.width = '15%'; st.textContent = '处理中';
    pollOne(idx, sd.job_id);
  })
  .catch(function() { st.textContent = '异常'; fl.className = 'fill fill-error'; sb.style.display = 'inline-block'; cc.style.display = 'none'; });
}

function pollOne(idx, jid) {
  if (cancelFlags[idx]) {
    document.getElementById('cs-' + idx).textContent = '已终止';
    document.getElementById('cf-' + idx).className = 'fill';
    document.getElementById('cf-' + idx).style.width = '0%';
    document.getElementById('ccb-' + idx).style.display = 'none';
    document.getElementById('csb-' + idx).style.display = 'inline-block';
    return;
  }
  fetch('/api/status/' + jid)
  .then(function(r) { return r.json(); })
  .then(function(d) {
    var st = document.getElementById('cs-' + idx), fl = document.getElementById('cf-' + idx);
    var sb = document.getElementById('csb-' + idx), cc = document.getElementById('ccb-' + idx), dl = document.getElementById('cd-' + idx);
    fl.style.width = d.progress + '%';
    st.textContent = d.progressText || '处理中';
    if (d.status === 'done') {
      st.textContent = '完成'; fl.className = 'fill fill-done'; fl.style.width = '100%'; cc.style.display = 'none';
      dl.style.display = 'inline-block'; dl.href = '/api/download-all/' + jid;
      return;
    }
    if (d.status === 'error' || d.status === 'cancelled') {
      st.textContent = d.status === 'error' ? '出错' : '已终止'; fl.className = 'fill';
      sb.style.display = 'inline-block'; cc.style.display = 'none';
      return;
    }
    setTimeout(function() { pollOne(idx, jid); }, 2000);
  })
  .catch(function() {
    document.getElementById('cs-' + idx).textContent = '断连';
    document.getElementById('cf-' + idx).className = 'fill fill-error';
    document.getElementById('csb-' + idx).style.display = 'inline-block';
    document.getElementById('ccb-' + idx).style.display = 'none';
  });
}

function cancelOne(idx) {
  cancelFlags[idx] = true;
  var jid = null;
  fetch('/api/status/' + jid)  // no-op just to have the pattern
  var st = document.getElementById('cs-' + idx), fl = document.getElementById('cf-' + idx);
  var sb = document.getElementById('csb-' + idx), cc = document.getElementById('ccb-' + idx), dl = document.getElementById('cd-' + idx);
  st.textContent = '已终止'; fl.className = 'fill'; fl.style.width = '0%';
  cc.style.display = 'none'; dl.style.display = 'none'; sb.style.display = 'inline-block';
}

function initApiKey() {
  var saved = localStorage.getItem('deepseek_apikey_md');
  if (saved) {
    document.getElementById('apiKey').value = saved;
    document.getElementById('apiKey').disabled = true;
  }
}

loadMineruJobs();
initApiKey();

</script>
</body>
</html>"""

@app.route('/md-mode')
def md_mode():
    return Response(HTML_MD_UI, mimetype='text/html')

# ============ 启 动 ============
if __name__ == '__main__':
    print("""
╔══════════════════════════════════════╗
║   教材四件套生成器  V2              ║
║   ✅ 多任务并行（最多6组）          ║
║   ✅ 一键取消（最高优先级）          ║
║   ✅ API Key 全局复用               ║
║                                      ║
║  浏览器访问: http://localhost:9527   ║
║  手机端: 同一WiFi下访问上述地址      ║
║                                      ║
║  按 Ctrl+C 停止服务                  ║
╚══════════════════════════════════════╝
    """)
    app.run(host='0.0.0.0', port=PORT, debug=False, threaded=True)
