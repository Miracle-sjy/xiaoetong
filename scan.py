#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
1. 给列表页 URL → 自动登录（Cookie 持久化）
2. 顺序点击每个视频 → 抓取 (m3u8, cookie)
3. 浏览器关闭后批量下载
"""
import json, time, os, sys, gzip
from urllib.parse import urljoin
from seleniumwire import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from datetime import datetime

# --------- 参数 ---------
BEGIN_URL   = "https://study.xiaoe-tech.com/"      # 去掉末尾空格
DOWNLOAD    = True
OUTPUT_DIR  = "videos"
os.makedirs(OUTPUT_DIR, exist_ok=True)
COOKIE_FILE = "cookies.json"

# --------- 启动浏览器 ---------
opt = Options()
opt.add_argument("--disable-blink-features=AutomationControlled")
service = Service(r"./chromedriver.exe")
driver = webdriver.Chrome(service=service, options=opt)
driver.set_window_size(1100, 800)

# --------- ① 登录（含 Cookie 复用） ---------
driver.get("https://study.xiaoe-tech.com/")
if os.path.exists(COOKIE_FILE):
    with open(COOKIE_FILE, encoding="utf-8") as f:
        cookies = json.load(f)
    for c in cookies:
        driver.add_cookie(c)
    driver.get(BEGIN_URL)
    print(">>> 已加载本地 Cookie，尝试自动登录")
else:
    driver.get(BEGIN_URL)
    print(">>> 未找到 Cookie 文件，需要手动扫码")

input(">>> 完成扫码/短信登录并进入课程列表页后，按回车继续：")
with open(COOKIE_FILE, "w", encoding="utf-8") as f:
    json.dump(driver.get_cookies(), f, ensure_ascii=False, indent=2)
print(">>> Cookie 已保存，下次自动登录")
driver.switch_to.window(driver.window_handles[-1])

# --------- ② 收集视频按钮 ---------
print(">>> 正在收集本页所有视频按钮 …")
buttons = driver.find_elements(By.XPATH, '//*[contains(@class, "sections_title_info")]')
if not buttons:
    input(">>> 未识别到视频条目，请手动点到**有视频列表**的页面再回车：")
    buttons = driver.find_elements(By.XPATH, '//*[contains(@class, "sections_title_info")]')
total = len(buttons)
print(f">>> 共识别到 {total} 个视频")

# --------- ③ 依次进入视频页：无正则硬切 ---------
url_cookie_list = []
for idx in range(1, total + 1):
    print(f"\n>>> [{idx}/{total}] 硬切视频链接 …")
    # ① 重新定位按钮 → 点击 → 让前端跳转到真实新视频
    btn = driver.find_element(By.XPATH, f'(//*[contains(@class, "sections_title_info")])[{idx}]')
    driver.execute_script("arguments[0].click();", btn)
    time.sleep(3)                   # 等跳转完成

    # ② 复制浏览器当前 URL（已包含真实、无规律的 videoId、biz_id 等）
    real_video_url = driver.current_url
    print("   已复制真实链接：", real_video_url[:80] + "...")

    # ③ 硬切同链接 → 强制重新加载（SPA 会重新发 getPlayUrl）
    driver.get(real_video_url)
    time.sleep(3)                   # 等页面重新请求

    # ④ 抓包逻辑保持你原样
    m3u8_url, cookie_str = None, ""
    t0 = time.time()
    while not m3u8_url and time.time() - t0 < 30:
        # 倒序遍历，抓到就 pop 掉，防止复用
        for i in range(len(driver.requests) - 1, -1, -1):
            req = driver.requests[i]
            if req.response and "getPlayUrl" in req.url and req.response.status_code == 200:
                try:
                    body_bytes = req.response.body
                    if body_bytes[:2] == b'\x1f\x8b':
                        body_bytes = gzip.decompress(body_bytes)
                    data = json.loads(body_bytes.decode())
                    play_info = list(data["data"].values())[0]
                    m3u8_url = play_info["play_list"]["720p_hls"]["play_url"]
                    cookie_str = "; ".join([c["name"] + "=" + c["value"] for c in driver.get_cookies()])
                    print("   ✅ 捕获 m3u8：", m3u8_url[:80] + "...")
                    driver.requests.pop(i)  # ← 删掉这条，下一轮就不会再命中
                    break
                except Exception as e:
                    print("   解析失败：", e)
        time.sleep(0.5)

    if m3u8_url:
        print(f"   📌 当前视频 m3u8 : {m3u8_url}")
        print(f"   📌 当前视频 cookie: {cookie_str[:80]}...")
        url_cookie_list.append((m3u8_url, cookie_str))

    # ⑤ 返回列表（后退即可）
    driver.back()
    time.sleep(2)
    driver.requests.clear()
    # 可选：等列表重新渲染完成再点下一个
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC

    WebDriverWait(driver, 10).until(
        EC.presence_of_element_located((By.XPATH, '//*[contains(@class, "sections_title_info")]'))
    )

# --------- ④ 关闭浏览器 ---------
driver.quit()
print(f"\n>>> 浏览器已关闭，共收集 {len(url_cookie_list)} 个视频")

# --------- ⑤ 批量下载 ---------
from xiaoetong import download_one_video   # 同目录文件

for idx, (m3u8, ck) in enumerate(url_cookie_list, 1):
    print(f"\n>>> 开始下载第 {idx} 个视频 ...")
    try:
        saved_path = download_one_video(m3u8, ck, idx=idx, out_dir=OUTPUT_DIR)
        print(f"   已保存为 {saved_path.name}")
    except Exception as e:
        print(f"   ⚠️  下载失败：{e}")
        continue

print("\n>>> 全部完成！视频保存在", OUTPUT_DIR)