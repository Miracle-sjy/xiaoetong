#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
单文件下载器 → 函数版
供 Selenium 主脚本调用：
    from downloader import download_one_video
    download_one_video(m3u8_url, cookie, idx=1, out_dir="videos")
"""
import os, sys, re, urllib.parse, requests, urllib3, shutil, subprocess, time
from pathlib import Path
from Crypto.Cipher import AES
from tqdm import tqdm

urllib3.disable_warnings()

# ---------- 内部工具 ----------
def _download(url: str, cookie: str) -> bytes:
    return requests.get(url, headers={"Cookie": cookie}, verify=False, timeout=30).content

# ---------- 对外唯一接口 ----------
def download_one_video(m3u8_url: str, cookie: str, idx: int = 1, out_dir: str = "videos"):
    """
    下载单个 m3u8 流并输出 mp4
    :param m3u8_url: 完整带 sign 的 m3u8 地址
    :param cookie:   登录态 Cookie
    :param idx:      序号，用于命名 filelist 与最终 mp4
    :param out_dir:  保存目录（不存在会自动建）
    :return:         最终 mp4 的 Path 对象（绝对路径）
    """
    out_dir = Path(out_dir).resolve()          # FIX-1 确保绝对路径
    out_dir.mkdir(exist_ok=True)

    work = Path(f"download_tmp_{idx}").resolve()
    work.mkdir(exist_ok=True)

    origin_cwd = os.getcwd()                   # FIX-2 记住原始目录
    os.chdir(work)

    try:
        # ① m3u8
        m3u8_text = _download(m3u8_url, cookie).decode()
        open("index.m3u8", "w", encoding="utf8").write(m3u8_text)

        # ② key
        key_url = re.search(r'URI="([^"]+)"', m3u8_text).group(1)
        key_url = urllib.parse.urljoin(m3u8_url, key_url)
        key = _download(key_url, cookie)[:16]

        # ③ ts 列表
        ts_list = [l for l in m3u8_text.splitlines() if l and not l.startswith("#")]

        # ④ 下载+解密
        for i, seg in enumerate(tqdm(ts_list, desc=f"视频{idx:02}")):
            ts_url = urllib.parse.urljoin(m3u8_url, seg)
            ct = _download(ts_url, cookie)
            pad_len = 16 - (len(ct) % 16)
            plain = AES.new(key, AES.MODE_CBC, b"\x00"*16).decrypt(ct + b"\x00"*pad_len)
            open(f"{i:05}.ts", "wb").write(plain)

        # ⑤ 合并
        with open("filelist.txt", "w", encoding="utf8") as f:
            f.writelines(f"file '{i:05}.ts'\n" for i in range(len(ts_list)))
        mp4_name = f"video_{idx:02}.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "filelist.txt",
             "-c", "copy", mp4_name],
            check=True
        )

        # ⑥ 搬出去（先回到原始目录再 move）
        os.chdir(origin_cwd)                                 # FIX-3 回到原地
        final_path = out_dir / mp4_name
        shutil.move(work / mp4_name, final_path)
        print(f"✅ 第 {idx} 个视频完成：{final_path}")
        return final_path
    finally:
        os.chdir(origin_cwd)                                 # 保证清理时也在原地
        shutil.rmtree(work, ignore_errors=True)

# ---------- 单独执行时走默认参数（调试用） ----------
if __name__ == "__main__":
    # 这里留你原来的测试链接，不改
    M3U8_URL = (
        "https://v-vod-k.h5.xed.plus/a8307e36f7a64aeeae086cc157bb356b/"
        "app6sk6ucfi2525/video/b_u_d4annhp6svgjjvltmli0/miixc7li01uo/drm/main.m3u8?"
        "sign=e25cd3bbab6454c7eab46c324cb54f6d&t=696560ec&us=KOtAIUNeJc"
    )
    COOKIE = "shop_version_type=4; ko_token=012fd8032c3f15e08232b2656432414f"
    try:
        download_one_video(M3U8_URL, COOKIE, idx=1)
    except Exception as e:
        print("❌ 单文件测试出错：", e)
        sys.exit(1)