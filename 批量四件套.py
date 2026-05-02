# -*- coding: utf-8 -*-
"""
批量四件套生成器 · CLI版
用法：
    python 批量四件套.py --md "<MD文件路径>" --key "sk-..." [--subject 数学] [--textbook 人教A版必修一] [--sections 1.3,1.4]
    
如果不指定 --sections，则自动识别全部章节并逐一生成。
"""

import re, os, sys, json, time, hashlib, argparse, requests
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

# ============ 配置 ============
SYSTEM_PROMPT = """你是高考教材学习资料生成系统，由985-211学习伙伴驱动。
你的任务是根据OCR文本生成4个Markdown文件。

================================================================================
第〇条：你必须遵守的铁律
================================================================================
1. OCR文本来自Tesseract中文识别，公式部分几乎必然乱码，你必须根据上下文语义修复为正确的LaTeX数学公式。
2. 例题必须全部摘取，不能遗漏任何一道。如果OCR文本不完整导致无法确认是否缺少例题，必须加备注说明。
3. 每个文件都必须达到详细、深入、有温度的质量标准。不得出现"简单概述""略"等偷懒字眼。

================================================================================
第一部分：例题拆解册 — 四件套核心
================================================================================
【完整性强制要求】
- 从OCR文本中提取所有例题，一道不能少
- 每个例题必须包含：【题眼】+ 【拆解分析】+ 【解题通法技巧】+ 【答案】

【格式模板】
# 例题拆解册
## 章节标题
> 注：本册例题全部忠实于课本原文。

知识点1：xxx
### 例题X-X ★
**（年份·学校/地区）** 题目...
【题眼】一句话说清楚快速解题的关键视角
【拆解分析】逐步拆解
【解题通法技巧】这类题的一般解法思路
【答案】xxx

================================================================================
第二部分：同类训练册
================================================================================
- 每道例题配2道同类变式题：同题型、同难度、同考点
- 变式原则：只换数字、换表达、换问法，不换核心考点
- 只给题目，不给答案
- 格式：训练N（★）——xxx（与例题X-X同类）

================================================================================
第三部分：答案汇总册
================================================================================
- 每题配完整解析，不只给答案
- 说明为什么是C、为什么不是B
- 要有易错点、通解方法
- 所有答案必须回溯验证

================================================================================
第四部分：章节学习导航
================================================================================
- 从高考命题人视角讲这节
- 考频统计 + 命题人出题角度 + 埋坑点 + 一题多解 + 思维方法 + 学习建议
- 语言有温度，像老师在跟你聊天
"""


def extract_sections(md_path):
    """从MD文件中提取所有章节的结构"""
    with open(md_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()
    
    # 替换图片路径为目录下images/
    base_dir = Path(md_path).parent
    img_dir = base_dir / 'images'
    
    sections = []
    cur_id, cur_name, cur_start = None, None, None
    
    for i, line in enumerate(lines):
        m = re.match(r'^#\s+(?:第[一二三四五六七八九十]+章\s+.*?\s+)?(\d+\.\d+)\s+(.+)$', line)
        if m:
            if cur_id:
                text = ''.join(lines[cur_start:i]).strip()
                # 替换图片路径
                if img_dir.exists():
                    text = re.sub(
                        r'!\[(.*?)\]\(images/([^)]+)\)',
                        lambda x: f'![{x.group(1)}]({img_dir / x.group(2)})',
                        text
                    )
                sections.append({
                    'id': cur_id,
                    'name': cur_name,
                    'text': text,
                    'start_line': cur_start,
                    'end_line': i
                })
            cur_id, cur_name, cur_start = m.group(1), m.group(2), i
    
    # 最后一节
    if cur_id:
        text = ''.join(lines[cur_start:]).strip()
        if img_dir.exists():
            text = re.sub(
                r'!\[(.*?)\]\(images/([^)]+)\)',
                lambda x: f'![{x.group(1)}]({img_dir / x.group(2)})',
                text
            )
        sections.append({
            'id': cur_id, 'name': cur_name, 'text': text,
            'start_line': cur_start, 'end_line': len(lines)
        })
    
    return sections


def generate_one_section(section, api_key, subject, textbook, output_dir):
    """为单个章节生成四件套"""
    sec_id = section['id']
    sec_name = section['name']
    sec_text = section['text'][:15000]  # 截取前15000字符
    
    print(f"\n{'='*60}")
    print(f"📖 正在生成 {sec_id} {sec_name}")
    print(f"   教材内容: {len(sec_text)} 字符")
    
    user_prompt = f"""请根据以下教材内容，生成"{subject}"教材"{textbook}"中第{sec_id}节"{sec_name}"的四件套学习资料。

章节信息：学科：{subject} 教材：{textbook} 章节号：{sec_id} 章节名：{sec_name}

====== 你必须严格遵循的格式 ======

【例题拆解册】按知识点分组，每组3~4道例题。每道题格式：
### 例题X-X ★/★★/★★★
**（年份·学校/地区）** 题目内容...
【题眼】一句话点破解题关键
【拆解分析】逐步拆解，每一步有解释
【解题通法技巧】这类题的一般解法思路/模型/套路，让学生举一反三
【答案】最终答案

【同类训练册】每题对应例题，标注"（与例题X-X同类）"
每道训练配2个变式，同题型同难度同考点。题号连续不重置。纯题目不写答案。

【答案汇总册】对应题号。每题：【答案】... 【解析】...（讲为什么是C、为什么不是B）
要有易错点、通解方法、数学思想。

【章节学习导航】从高考命题人视角讲这一节：
- 这节训练什么能力
- 高考考频统计（表格）
- 命题人怎么出题、埋什么坑
- 一题多解展示
- 需用到的思维
- 学习建议（口语化有温度）

====== 教材内容 ======
{sec_text}

输出时用 ---FILE_START:文件名--- 和 ---FILE_END--- 包裹四个文件。
文件名格式：例题拆解册_{sec_id}.md, 同类训练册_{sec_id}.md, 答案汇总册_{sec_id}.md, 章节学习导航_{sec_id}.md"""

    print(f"   🔄 调用AI...", end='', flush=True)
    
    try:
        resp = requests.post(
            "https://api.deepseek.com/chat/completions",
            headers={'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'},
            json={
                'model': 'deepseek-v4-flash',
                'messages': [
                    {'role': 'system', 'content': SYSTEM_PROMPT},
                    {'role': 'user', 'content': user_prompt}
                ],
                'reasoning_effort': 'max',
                'max_tokens': 384000
            },
            timeout=600
        )
        
        if resp.status_code != 200:
            print(f"\n   ❌ API错误 ({resp.status_code}): {resp.text[:200]}")
            return False
        
        result = resp.json()
        ai_text = result['choices'][0]['message']['content']
        print(f" ✅ ({len(ai_text)} 字符)")
        
        # 解析输出
        file_pattern = re.compile(
            r'---FILE_START:\s*(.+?)---\s*\n(.*?)(?:---FILE_END|---FILE_END_)', re.DOTALL
        )
        matches = file_pattern.findall(ai_text)
        
        if not matches:
            # 没按格式输出，整个保存
            out_path = output_dir / f'四件套_{sec_id}.md'
            out_path.write_text(ai_text, encoding='utf-8')
            print(f"   💾 保存: {out_path.name}")
            return True
        
        section_dir = output_dir / sec_id
        section_dir.mkdir(parents=True, exist_ok=True)
        
        for fname, fcontent in matches:
            fname = fname.strip()
            if not fname.endswith('.md'):
                fname += '.md'
            out_path = section_dir / fname
            out_path.write_text(fcontent.strip(), encoding='utf-8')
            print(f"   💾 {fname} ({len(fcontent)} 字符)")
        
        return True
        
    except Exception as e:
        print(f"\n   ❌ 异常: {str(e)[:200]}")
        return False


def main():
    parser = argparse.ArgumentParser(description='批量四件套生成器')
    parser.add_argument('--md', help='MD文件路径（不填则自动检测MinerU最新输出）')
    parser.add_argument('--key', help='DeepSeek API Key（不填则运行时输入）')
    parser.add_argument('--subject', default='数学', help='学科')
    parser.add_argument('--textbook', default='人教A版必修一', help='教材版本')
    parser.add_argument('--sections', help='指定章节，逗号分隔（如 1.5,2.1），不指定则全部')
    parser.add_argument('--after', help='从某节之后开始（如 --after 1.5 则从2.1开始）')
    parser.add_argument('--skip', help='跳过的章节，逗号分隔（如 1.3,1.4,1.5）')
    parser.add_argument('--output', default='./四件套输出', help='输出目录')
    
    args = parser.parse_args()
    
    # Key：不填则运行时输入
    api_key = args.key
    if not api_key:
        api_key = input("🔑 请输入 DeepSeek API Key: ").strip()
        if not api_key:
            print("❌ 需要 API Key 才能运行")
            sys.exit(1)
    
    # MD路径：不填则自动检测 MinerU 最新输出（优先选带 pages_28-157 的，即第一章内容）
    md_path = args.md
    if not md_path:
        mineru_dir = Path("C:/Users/Administrator/MinerU")
        if mineru_dir.exists():
            candidates = []
            for f in sorted(mineru_dir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
                if f.is_dir() and '-' in f.name:
                    md_files = list(f.glob("*markdown*.md"))
                    if md_files:
                        candidates.append((f, md_files[0]))
            # 优先选 pages_28-157（第一章常用逻辑用语先做）
            for folder, md in candidates:
                if 'pages_28-157' in folder.name:
                    md_path = str(md)
                    print(f"📂 自动检测到: {folder.name}")
                    break
            if not md_path and candidates:
                md_path = str(candidates[0][1])
                print(f"📂 自动检测到: {candidates[0][0].name}")
        if not md_path:
            print("❌ 未指定 MD 文件路径，且自动检测失败")
            sys.exit(1)
    
    md_path = Path(md_path)
    if not md_path.exists():
        print(f"❌ 文件不存在: {md_path}")
        sys.exit(1)
    
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # 提取章节
    print(f"📂 读取MD文件...")
    all_sections = extract_sections(str(md_path))
    print(f"   共 {len(all_sections)} 个章节")
    
    # 筛选指定章节
    if args.sections:
        wanted = set(args.sections.split(','))
        sections = [s for s in all_sections if s['id'] in wanted]
        print(f"   指定 {len(sections)} 个章节: {', '.join(s['id'] for s in sections)}")
    elif args.after:
        # 从某节之后开始（数值比较）
        after_id = args.after
        sections = [s for s in all_sections if s['id'] > after_id]
        print(f"   跳过 {after_id} 及之前，剩余 {len(sections)} 节")
    elif args.skip:
        skipped = set(args.skip.split(','))
        sections = [s for s in all_sections if s['id'] not in skipped]
        print(f"   跳过 {args.skip}，剩余 {len(sections)} 节")
    else:
        sections = all_sections
        print(f"   全部 {len(sections)} 个章节")
    
    if not sections:
        print("⚠️  没有需要生成的章节")
        sys.exit(0)
    
    print(f"\n{'='*60}")
    print(f"\n🚀 开始批量生成（共 {len(sections)} 节）")
    print(f"{'='*60}")
    
    start_time = time.time()
    success = 0
    fail = 0
    
    # 串行（稳妥）
    for i, section in enumerate(sections):
        print(f"\n[{i+1}/{len(sections)}]", end='')
        ok = generate_one_section(section, api_key, args.subject, args.textbook, output_dir)
        if ok:
            success += 1
        else:
            fail += 1
    
    elapsed = time.time() - start_time
    print(f"\n{'='*60}")
    print(f"🏁 完成！成功 {success} 节，失败 {fail} 节")
    print(f"   耗时: {elapsed:.0f} 秒")
    print(f"   输出: {output_dir.absolute()}")


if __name__ == '__main__':
    main()
