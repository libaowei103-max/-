#!/usr/bin/env python3
"""
教材四件套自动生成器
===================
使用方法：
  1. 双击运行本文件，或执行: python 教材四件套生成器.py
  2. 浏览器访问 http://localhost:9527
  3. 拖入PDF，填写页数，等待10分钟，下载4个文件

支持手机端访问（需在同一网络下，用手机浏览器访问电脑IP:9527）
"""

import os, sys, json, time, hashlib, re, threading, logging, uuid
from pathlib import Path
from flask import Flask, request, jsonify, send_file, Response
import fitz  # PyMuPDF
import subprocess

# ============ 配 置 ============
PORT = 9527
UPLOAD_DIR = Path(__file__).parent / "_四件套缓存"
UPLOAD_DIR.mkdir(exist_ok=True)
DEEPSEEK_API = "https://api.deepseek.com/chat/completions"

app = Flask(__name__)

# ============ 全局状态跟踪 ============
jobs = {}  # job_id -> {status, progress, files, error}

# ============ 内嵌 HTML 前端 ============
HTML_UI = r"""
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0,maximum-scale=1.0,user-scalable=no">
<title>教材四件套生成器</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;background:#f0f2f5;color:#1a1a2e;min-height:100vh}
.container{max-width:700px;margin:0 auto;padding:16px}
h1{font-size:22px;font-weight:700;margin:20px 0 6px;text-align:center}
.subtitle{text-align:center;color:#666;font-size:14px;margin-bottom:20px}
.card{background:#fff;border-radius:12px;padding:20px;margin-bottom:16px;box-shadow:0 2px 8px rgba(0,0,0,.08)}
.card-title{font-size:15px;font-weight:600;margin-bottom:12px;color:#1a1a2e}

/* 拖拽区 */
.drop-zone{border:2px dashed #ccc;border-radius:10px;padding:30px 20px;text-align:center;cursor:pointer;transition:.2s;background:#fafafa}
.drop-zone:hover,.drop-zone.dragover{border-color:#4a6cf7;background:#f0f4ff}
.drop-zone .icon{font-size:40px;margin-bottom:10px;display:block}
.drop-zone .hint{color:#999;font-size:13px;margin-top:6px}
.file-info{display:none;padding:12px;background:#f5f7ff;border-radius:8px;margin-top:10px}
.file-info .name{font-weight:600;font-size:14px}
.file-info .size{color:#888;font-size:12px}

/* 表单 */
.form-row{display:flex;gap:12px;margin-bottom:12px}
.form-group{flex:1}
label{display:block;font-size:13px;font-weight:500;margin-bottom:4px;color:#555}
input{width:100%;padding:10px 12px;border:1px solid #ddd;border-radius:8px;font-size:14px;transition:.2s}
input:focus{border-color:#4a6cf7;outline:none;box-shadow:0 0 0 3px rgba(74,108,247,.15)}
input[type=number]{-moz-appearance:textfield}

/* 按钮 */
.btn{display:block;width:100%;padding:14px;border:none;border-radius:10px;font-size:16px;font-weight:600;cursor:pointer;transition:.2s;text-align:center}
.btn-primary{background:#4a6cf7;color:#fff}
.btn-primary:hover{background:#3b5de7}
.btn-primary:disabled{background:#a0b4f7;cursor:not-allowed}
.btn-success{background:#10b981;color:#fff}
.btn-success:hover{background:#059669}

/* 进度 */
.progress-wrap{display:none;margin-top:12px}
.progress-bar{height:6px;background:#e5e7eb;border-radius:3px;overflow:hidden}
.progress-fill{height:100%;background:#4a6cf7;border-radius:3px;width:0%;transition:width .5s}
.progress-text{font-size:13px;color:#666;margin-top:6px;text-align:center}
.log-box{max-height:200px;overflow-y:auto;background:#1a1a2e;color:#e0e0e0;border-radius:8px;padding:12px;font-size:12px;font-family:monospace;line-height:1.6;display:none;margin-top:8px}
.log-line{white-space:pre-wrap;word-break:break-all}
.log-line.info{color:#60a5fa}
.log-line.done{color:#34d399}
.log-line.warn{color:#fbbf24}
.log-line.err{color:#f87171}

/* 下载区 */
.download-grid{display:none;gap:10px;margin-top:10px}
.download-item{background:#f9fafb;border:1px solid #e5e7eb;border-radius:8px;padding:12px;display:flex;justify-content:space-between;align-items:center}
.download-item .name{font-size:14px;font-weight:500}
.download-item .size{font-size:11px;color:#999}
.download-link{background:#10b981;color:#fff;padding:6px 14px;border-radius:6px;text-decoration:none;font-size:13px;font-weight:500}

/* API Key */
.api-key-hint{font-size:12px;color:#888;margin-top:4px}

/* 状态tag */
.tag{display:inline-block;padding:2px 8px;border-radius:4px;font-size:11px;font-weight:500}
.tag-ok{background:#d1fae5;color:#065f46}
.tag-warn{background:#fef3c7;color:#92400e}

/* 响应式 */
@media(max-width:480px){
  .container{padding:12px}
  .card{padding:14px}
  .form-row{flex-direction:column;gap:8px}
  .drop-zone{padding:20px 12px}
}
</style>
</head>
<body>
<div class="container">
  <h1>📚 教材四件套生成器</h1>
  <p class="subtitle">拖入教材PDF → 填页数 → 10分钟出4个学习文件</p>

  <!-- 步骤1: API Key -->
  <div class="card">
    <div class="card-title">🔑 DeepSeek API Key</div>
    <input type="password" id="apiKey" placeholder="sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx" value="">
    <p class="api-key-hint">从 platform.deepseek.com 获取。Key 仅存本地，不会被上传到别处。</p>
  </div>

  <!-- 步骤2: 上传PDF -->
  <div class="card">
    <div class="card-title">📄 上传教材PDF</div>
    <div class="drop-zone" id="dropZone">
      <span class="icon">📁</span>
      <div><strong>拖拽PDF到此处</strong></div>
      <div class="hint">或点击选择文件</div>
    </div>
    <div class="file-info" id="fileInfo">
      <div class="name" id="fileName"></div>
      <div class="size" id="fileSize"></div>
    </div>
    <input type="file" id="fileInput" accept=".pdf" style="display:none">
  </div>

  <!-- 步骤3: 页数 + 章节 -->
  <div class="card">
    <div class="card-title">📐 页码范围 + 章节信息</div>
    <div class="form-row">
      <div class="form-group">
        <label>起始页</label>
        <input type="number" id="startPage" min="1" value="1" placeholder="如 19">
      </div>
      <div class="form-group">
        <label>结束页</label>
        <input type="number" id="endPage" min="1" value="1" placeholder="如 27">
      </div>
    </div>
    <div class="form-row">
      <div class="form-group">
        <label>章节号（如 1.2）</label>
        <input type="text" id="sectionId" placeholder="1.2">
      </div>
      <div class="form-group">
        <label>章节名（如 集合间的基本关系）</label>
        <input type="text" id="sectionName" placeholder="集合间的基本关系">
      </div>
    </div>
  </div>

  <!-- 步骤4: 学科 + 教材 信息 -->
  <div class="card">
    <div class="card-title">📖 教材信息</div>
    <div class="form-row">
      <div class="form-group">
        <label>学科</label>
        <input type="text" id="subject" value="数学" placeholder="数学">
      </div>
      <div class="form-group">
        <label>教材版本</label>
        <input type="text" id="textbook" value="人教A版必修一" placeholder="人教A版必修一">
      </div>
    </div>
  </div>

  <!-- 步骤5: 开始 -->
  <button class="btn btn-primary" id="startBtn" onclick="startProcess()">🚀 开始生成四件套</button>

  <!-- 进度 -->
  <div class="card" id="progressCard" style="display:none">
    <div class="card-title">⏳ 处理进度</div>
    <div class="progress-wrap" id="progressWrap" style="display:block">
      <div class="progress-bar"><div class="progress-fill" id="progressFill"></div></div>
      <div class="progress-text" id="progressText">准备中...</div>
    </div>
    <div class="log-box" id="logBox"></div>
  </div>

  <!-- 下载 -->
  <div class="card" id="downloadCard" style="display:none">
    <div class="card-title">✅ 生成完成！下载四件套</div>
    <div class="download-grid" id="downloadGrid"></div>
    <button class="btn btn-success" id="zipBtn" onclick="downloadAll()" style="margin-top:10px">📦 打包下载全部</button>
  </div>

  <!-- 说明 -->
  <div class="card" style="background:#fefce8;font-size:13px;color:#666;line-height:1.7">
    <strong>📌 使用说明</strong><br>
    ① 填入你的 DeepSeek API Key（不会外传）<br>
    ② 拖入教材 PDF 文件<br>
    ③ 填写要处理的页码范围（如 19-27）<br>
    ④ 填写章节信息（如 1.2 / 集合间的基本关系）<br>
    ⑤ 点击开始，等待约 5-15 分钟<br>
    ⑥ 下载生成的 4 个学习文件<br><br>
    <strong>📱 手机端使用：</strong><br>
    电脑启动服务后，同一 WiFi 下用手机浏览器访问<br>
    <code id="localUrl" style="background:#fff5f5;padding:2px 6px;border-radius:3px">http://电脑IP:9527</code>
  </div>
</div>

<script>
let currentFile = null;
let currentJobId = null;
let pollTimer = null;

// 拖拽上传
const dz = document.getElementById('dropZone');
const fi = document.getElementById('fileInput');
dz.addEventListener('click',() => fi.click());
dz.addEventListener('dragover',e => {e.preventDefault();dz.classList.add('dragover')});
dz.addEventListener('dragleave',() => dz.classList.remove('dragover'));
dz.addEventListener('drop',e => {e.preventDefault();dz.classList.remove('dragover');handleFile(e.dataTransfer.files[0])});
fi.addEventListener('change',e => handleFile(e.target.files[0]));

function handleFile(file){
  if(!file || file.type !== 'application/pdf') return alert('请选择PDF文件');
  currentFile = file;
  document.getElementById('fileInfo').style.display = 'block';
  document.getElementById('fileName').textContent = file.name;
  document.getElementById('fileSize').textContent = (file.size/1024/1024).toFixed(1) + ' MB';
  dz.querySelector('.hint').textContent = '✅ 已选择文件';
}

// 日志
function log(msg, type='info'){
  const box = document.getElementById('logBox');
  box.style.display = 'block';
  const div = document.createElement('div');
  div.className = 'log-line ' + type;
  div.textContent = '[' + new Date().toLocaleTimeString() + '] ' + msg;
  box.appendChild(div);
  box.scrollTop = box.scrollHeight;
}

function setProgress(pct, text){
  document.getElementById('progressFill').style.width = pct + '%';
  document.getElementById('progressText').textContent = text;
}

// 开始处理
async function startProcess(){
  const apiKey = document.getElementById('apiKey').value.trim();
  if(!apiKey) return alert('请先填入 DeepSeek API Key');
  if(!currentFile) return alert('请先上传PDF文件');

  const startP = parseInt(document.getElementById('startPage').value);
  const endP = parseInt(document.getElementById('endPage').value);
  if(!startP || !endP || startP > endP) return alert('页码范围不合法');

  const sectionId = document.getElementById('sectionId').value.trim() || '未知';
  const sectionName = document.getElementById('sectionName').value.trim() || '未知';
  const subject = document.getElementById('subject').value.trim() || '数学';

  // UI切换
  document.getElementById('startBtn').disabled = true;
  document.getElementById('startBtn').textContent = '⏳ 处理中...';
  document.getElementById('progressCard').style.display = 'block';
  document.getElementById('downloadCard').style.display = 'none';
  document.getElementById('logBox').innerHTML = '';
  document.getElementById('logBox').style.display = 'block';
  setProgress(2, '上传文件...');

  // 上传PDF
  const formData = new FormData();
  formData.append('pdf', currentFile);
  formData.append('startPage', startP);
  formData.append('endPage', endP);
  formData.append('sectionId', sectionId);
  formData.append('sectionName', sectionName);
  formData.append('subject', subject);
  formData.append('textbook', document.getElementById('textbook').value.trim() || '');
  formData.append('apiKey', apiKey);

  try {
    log('上传PDF中...');
    const resp = await fetch('/api/start', {method:'POST', body:formData});
    const data = await resp.json();
    if(data.error) throw new Error(data.error);
    currentJobId = data.jobId;
    log('任务已提交，ID: ' + currentJobId, 'done');
    startPolling();
  } catch(e) {
    log('上传失败: ' + e.message, 'err');
    document.getElementById('startBtn').disabled = false;
    document.getElementById('startBtn').textContent = '🚀 开始生成四件套';
  }
}

// 轮询进度
function startPolling(){
  if(pollTimer) clearInterval(pollTimer);
  pollTimer = setInterval(async () => {
    if(!currentJobId) return;
    try {
      const resp = await fetch('/api/status/' + currentJobId);
      const data = await resp.json();
      setProgress(data.progress, data.progressText || '');
      if(data.log && data.log.length > 0){
        data.log.forEach(l => {
          if(!document.querySelector(`[data-msg="${l.msg}"]`)){
            log(l.msg, l.type);
          }
        });
      }
      if(data.status === 'done'){
        clearInterval(pollTimer);
        pollTimer = null;
        onDone(data.files);
      } else if(data.status === 'error'){
        clearInterval(pollTimer);
        pollTimer = null;
        log('❌ 错误: ' + data.error, 'err');
        document.getElementById('startBtn').disabled = false;
        document.getElementById('startBtn').textContent = '🚀 重新生成';
      }
    } catch(e) {
      // 忽略临时网络错误
    }
  }, 1500);
}

// 完成
function onDone(files){
  setProgress(100, '✅ 生成完成！');
  log('四件套全部生成完毕！', 'done');
  document.getElementById('startBtn').disabled = false;
  document.getElementById('startBtn').textContent = '🚀 再次生成';
  document.getElementById('downloadCard').style.display = 'block';

  const grid = document.getElementById('downloadGrid');
  grid.style.display = 'grid';
  grid.innerHTML = '';
  const names = ['例题拆解册','同类训练册','答案汇总册','章节学习导航'];
  const icons = ['📝','✏️','✅','🧭'];
  files.forEach((f,i) => {
    const div = document.createElement('div');
    div.className = 'download-item';
    div.innerHTML = '<div><div class="name">' + icons[i] + ' ' + names[i] + '</div><div class="size">' + (f.size/1024).toFixed(0) + ' KB</div></div><a class="download-link" href="/api/download/' + f.name + '" download>下载</a>';
    grid.appendChild(div);
  });
}

// 打包下载
function downloadAll(){
  if(currentJobId) window.location.href = '/api/download-all/' + currentJobId;
}

// 显示本机IP
fetch('/api/ip').then(r=>r.text()).then(ip => {
  document.getElementById('localUrl').textContent = 'http://' + ip + ':9527';
}).catch(()=>{});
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
SYSTEM_PROMPT = """你是高考教材学习资料生成系统。你的任务是根据OCR文本生成4个Markdown文件。

## 核心原则

### 1. 例题拆解册规则
- 例题必须100%还原课本原文，一个字一个符号不能改
- 禁止加"（改编）"字样
- 题后必须含：【题眼】+【拆解分析】+【答案】
- 按知识点/能力点/易错点/综合题分栏目组织
- 每道题标注星级（★~★★★★★）
- 答案统一放在文档后半部分，用"---"分隔

### 2. 星级评判标准（基于学科网得分率）
★ 得分率≥0.94 简单 — 直接考查基本概念
★★ 得分率0.85~0.94 较易 — 需简单运算
★★★ 得分率0.65~0.85 中等 — 组合两个知识点
★★★★ 得分率0.50~0.65 较难 — 多步推理/分类讨论
★★★★★ 得分率≤0.40 很难 — 压轴难度

### 3. 同类训练册规则
- 每道例题配2道同类变式题（难度递进）
- 变式原则：保持核心考点不变，换数字/换条件表达
- 纯题目无答案（答案放在答案汇总册）

### 4. 答案汇总册规则
- 每题配完整解析，说明解题思路
- 必须验证答案正确性（回溯检验）
- LaTeX公式中上标含*时用\\mathbb{N}^{\\ast}写法

### 5. 章节学习导航规则
- 大白话风格，像老师聊天
- 七大板块：学什么→考什么→能力→思路→易错坑→教材本质→建议
- 引用高考命题研究的考点定位
- 只写通解通法，不堆偏怪技巧
- 标注最常见的易错坑

### 6. 高考命题导向
- 集合概念题通常在第1-3题，基础题
- 核心：概念理解 + 基本运算 + 逻辑严谨
- "多想少算"理念：解法多样性
- 空集陷阱是必考重点
- 回归教材，面向全体考生

### 7. 输出格式
你必须输出严格按以下顺序的4个文件内容，每个文件用标记分隔：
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
---FILE_END---"""

# ============ Flask 路 由 ============

@app.route('/')
def index():
    return Response(HTML_UI, mimetype='text/html')

@app.route('/api/ip')
def get_ip():
    import socket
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
        'textbook': textbook
    }
    jobs[job_id] = job

    # 保存PDF
    pdf_path = job_dir / 'source.pdf'
    pdf.save(str(pdf_path))

    # 后台线程处理
    def process():
        try:
            job['log'].append({'msg': f'PDF已保存，共{end_page-start_page+1}页', 'type': 'info'})
            
            # 1. 提取页面
            job['progress'] = 10
            job['progressText'] = '提取页面中...'
            doc = fitz.open(str(pdf_path))
            ocr_texts = []
            total_pages = end_page - start_page + 1

            for idx, i in enumerate(range(start_page-1, end_page)):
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
            full_ocr = '\n\n'.join(ocr_texts)
            job['log'].append({'msg': f'OCR完成，共{total_pages}页，{len(full_ocr)}字符', 'type': 'done'})

            # 2. 构建Prompt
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

            # 调用AI
            result = call_deepseek(SYSTEM_PROMPT, user_prompt, api_key)
            job['log'].append({'msg': 'AI分析完成，正在解析结果...', 'type': 'done'})

            # 3. 解析结果，拆分文件
            job['progress'] = 85
            job['progressText'] = '解析AI输出，生成文件...'

            # 用文件标记拆分
            pattern = r'---FILE_START:(.+?)---\n(.*?)---FILE_END---'
            matches = re.findall(pattern, result, re.DOTALL)
            
            file_suffixes = ['例题拆解册', '同类训练册', '答案汇总册', '章节学习导航']
            output_files = {}

            if matches:
                for fname, content in matches:
                    output_files[fname] = content.strip()
            else:
                # fallback: 按关键词切分
                for suffix in file_suffixes:
                    start_marker = f'# {suffix}'
                    if suffix == '章节学习导航':
                        start_marker = '# 章节学习导航'
                    
                    parts = result.split(start_marker, 1)
                    if len(parts) > 1:
                        result = parts[0]
                        content = parts[1]
                        end_marker = '# '
                        next_part = result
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
                    # 尝试不包含章节号命名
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
                    # 生成备用内容
                    fallback = f"# {suffix}\n## {section_id} {section_name}\n\n> AI生成失败，请重试。"
                    out_path.write_text(fallback, encoding='utf-8')
                    written.append({'name': fname, 'size': len(fallback), 'path': str(out_path)})
                    job['log'].append({'msg': f'⚠️ {fname} 使用备用内容', 'type': 'warn'})

            job['files'] = written
            job['status'] = 'done'
            job['progress'] = 100
            job['progressText'] = '✅ 全部完成！'

        except Exception as e:
            job['status'] = 'error'
            job['error'] = str(e)
            job['log'].append({'msg': f'❌ 错误: {str(e)}', 'type': 'err'})
            job['progressText'] = '❌ 处理失败'

    threading.Thread(target=process, daemon=True).start()
    return jsonify({'jobId': job_id})

@app.route('/api/status/<job_id>')
def get_status(job_id):
    job = jobs.get(job_id)
    if not job:
        return jsonify({'status': 'not_found'}), 404
    
    # 限制日志长度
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
    # 在所有job的目录里查找
    for jid, job in jobs.items():
        fpath = job['dir'] / filename
        if fpath.exists():
            return send_file(str(fpath), as_attachment=True, download_name=filename)
    return '文件不存在', 404

@app.route('/api/download-all/<job_id>')
def download_all(job_id):
    import zipfile
    from io import BytesIO
    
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

# ============ 启 动 ============
if __name__ == '__main__':
    print("""
╔════════════════════════════════════╗
║     教材四件套生成器  v1.0        ║
║                                    ║
║  浏览器访问: http://localhost:9527 ║
║  手机端: 同一WiFi下访问上述地址    ║
║                                    ║
║  按 Ctrl+C 停止服务                ║
╚════════════════════════════════════╝
    """)
    app.run(host='0.0.0.0', port=PORT, debug=False, threaded=True)
