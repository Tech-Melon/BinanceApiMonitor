import time
import random
import threading
import re
import json
import os
from curl_cffi import requests  # 统一使用 curl_cffi
from loguru import logger

# ================= 配置区域 =================
TG_BOT_TOKEN = "你的tg api key"
TG_CHAT_ID = "要推送的tg群组"
TG_CHANNEL_ID = "要推送的tg频道"
#代理，不会弄问ai，建议使用日本节点，新加坡应该也行，我的10808是v2rayn的代理端口，clash应该是其他端口，问ai就行
PROXIES = {"http": "http://127.0.0.1:10808", "https": "http://127.0.0.1:10808"}

# 接口地址
BINANCE_API = "https://api.binance.com/api/v3/exchangeInfo"
MEME_API_URL = "https://four.meme/meme-api/v1/public/ticker"

HISTORY_FILE = "binance_history.json"
# ===========================================

binance_history_cache = set()


def load_history():
    global binance_history_cache
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                binance_history_cache = set(data)
            logger.info(f"📚 已加载历史记录，共 {len(binance_history_cache)} 条")
        except Exception as e:
            logger.error(f"读取历史文件失败: {e}")
    else:
        logger.info("🆕 未发现历史文件，将创建新的记录。")


def save_history():
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(list(binance_history_cache), f, ensure_ascii=False, indent=4)
    except Exception as e:
        logger.error(f"保存历史文件失败: {e}")


def push_to_tg(message):
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        return
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    payload = {"chat_id": TG_CHAT_ID, "text": message}
    try:
        # 使用 curl_cffi 发送 POST
        requests.post(
            url, json=payload, proxies=PROXIES, impersonate="chrome110", timeout=10
        )
    except Exception as e:
        logger.error(f"TG 私聊推送异常: {str(e)}")


def push_to_tg_channel(message):
    if not TG_BOT_TOKEN or not TG_CHANNEL_ID:
        return
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    payload = {"chat_id": TG_CHANNEL_ID, "text": message}
    try:
        requests.post(
            url, json=payload, proxies=PROXIES, impersonate="chrome110", timeout=10
        )
    except Exception as e:
        logger.error(f"TG 频道推送异常: {str(e)}")


# ================= 业务逻辑 =================


def detect_binance_chinese():
    """币安中文检测"""
    try:
        # 使用 impersonate 绕过可能的 TLS 指纹检测
        res = requests.get(
            BINANCE_API, proxies=PROXIES, impersonate="chrome110", timeout=10
        )
        data = res.json()

        full_text_str = json.dumps(data, ensure_ascii=False)
        chinese_pattern = re.compile(r"[\u4e00-\u9fa5]+")
        current_matches = set(chinese_pattern.findall(full_text_str))

        if current_matches:
            new_items = current_matches - binance_history_cache
            if new_items:
                logger.success(f"🔥 发现 {len(new_items)} 个币安新中文词条！")
                details_list = []
                symbols_list = data.get("symbols", [])

                for item in symbols_list:
                    item_str = json.dumps(item, ensure_ascii=False)
                    item_matches = set(chinese_pattern.findall(item_str))
                    found_new = item_matches.intersection(new_items)
                    if found_new:
                        details_list.append(
                            f"🪙 币种: {item.get('baseAsset')} ({item.get('symbol')})\n📝 内容: {', '.join(found_new)}"
                        )

                if not details_list:
                    details_list.append(f"⚠️ 全局位置发现: {', '.join(new_items)}")

                push_msg = (
                    "🚨🚨🚨 Binance API 发现新中文 🚨🚨🚨\n----------------------\n"
                    + "\n\n".join(details_list)
                    + "\n----------------------"
                )
                push_to_tg_channel(push_msg)
                binance_history_cache.update(new_items)
                save_history()
    except Exception as e:
        logger.error(f"Binance 检测出错: {e}")


class MemeTickerMonitor:
    def __init__(self):
        self.known_symbols = set()
        self.is_initialized = False
        self.headers = {
            "Accept": "application/json, text/plain, */*",
            "Content-Type": "application/json",
            "Origin": "https://four.meme",
            "Referer": "https://four.meme/",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        }

    def fetch_tickers(self):
        try:
            # 必须使用 POST，且提供正确的 Payload
            payload = {
                "page": 1,
                "pageSize": 20,
                "sort": "created_at",
                "direction": "desc",
            }
            response = requests.post(
                MEME_API_URL,
                headers=self.headers,
                json=payload,
                impersonate="chrome110",
                proxies=PROXIES,
                timeout=20,
            )

            if response.status_code == 200:
                data_json = response.json()
                if data_json.get("code") == 0 or data_json.get("success"):
                    return data_json.get("data", [])
                logger.error(f"Meme API 逻辑错误: {data_json}")
            else:
                logger.warning(
                    f"Meme 请求失败 [{response.status_code}]: {response.text[:50]}"
                )
        except Exception as e:
            logger.error(f"Meme 请求异常: {e}")
        return None

    def check(self):
        tickers = self.fetch_tickers()
        if tickers is not None:
            current_symbols = {item["symbol"] for item in tickers}
            if not self.is_initialized:
                self.known_symbols = current_symbols
                self.is_initialized = True
                logger.info(
                    f"✅ Meme 初始化成功，共 {len(self.known_symbols)} 个交易对"
                )
            else:
                new_symbols = current_symbols - self.known_symbols
                if new_symbols:
                    for sym in new_symbols:
                        detail = next((t for t in tickers if t["symbol"] == sym), {})
                        price = detail.get("price", "N/A")
                        msg = f"🚨🚨🚨 Four.Meme 检出新币:\n【{sym}】\n价格: {price}\n"
                        logger.success(msg)
                        push_to_tg_channel(msg)
                    self.known_symbols.update(new_symbols)


# ================= 线程任务 =================


def run_binance_thread():
    logger.info("启动 Binance 监控线程...")
    cnt = 0
    while True:
        cnt += 1
        if cnt % 20 == 0:
            logger.info(f"🔄 Binance 已监控 {cnt} 次，共发现 {len(binance_history_cache)} 个新词条")
        detect_binance_chinese()
        time.sleep(1)  # 币安 API 频率限制较松，1秒一次较安全


def run_meme_thread():
    logger.info("启动 Meme 监控线程...")
    monitor = MemeTickerMonitor()
    cnt = 0
    while True:
        cnt += 1
        if cnt % 5 == 0:
            logger.info(f"🔄 Meme 已监控 {cnt} 次")
        monitor.check()
        time.sleep(5)


# ================= 主程序 =================

if __name__ == "__main__":
    logger.add("monitor.log", rotation="10 MB", encoding="utf-8")
    load_history()

    threads = [
        threading.Thread(target=run_binance_thread, name="Binance", daemon=True),
        threading.Thread(target=run_meme_thread, name="Meme", daemon=True),
    ]

    for t in threads:
        t.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.warning("程序已手动停止")
