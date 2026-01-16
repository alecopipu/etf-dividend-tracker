#!/usr/bin/env python3
"""
ETF 股息資料爬蟲
從 Goodinfo 和證交所取得 ETF 股息相關資料
"""

import json
import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests
from bs4 import BeautifulSoup

# 設定
DATA_DIR = Path(__file__).parent.parent / 'data'
REQUEST_DELAY = 2  # 請求間隔秒數

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
    'Accept-Language': 'zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7',
}

# 主要 ETF 代碼列表
ETF_CODES = [
    '0050', '0051', '0052', '0053', '0055', '0056', '0057', '006201', '006203', '006204',
    '006208', '00690', '00692', '00701', '00713', '00728', '00730', '00731', '00733',
    '00850', '00878', '00881', '00891', '00892', '00893', '00894', '00895', '00896',
    '00900', '00901', '00904', '00905', '00907', '00908', '00912', '00913', '00915',
    '00918', '00919', '00921', '00922', '00923', '00927', '00929', '00930', '00932',
    '00934', '00935', '00936', '00937', '00939', '00940', '00941', '00943', '00944',
]


def fetch_with_retry(url: str, max_retries: int = 3) -> requests.Response | None:
    """帶重試機制的 HTTP GET 請求"""
    for attempt in range(max_retries):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=30)
            resp.raise_for_status()
            return resp
        except requests.RequestException as e:
            print(f"  請求失敗 (嘗試 {attempt + 1}/{max_retries}): {e}")
            if attempt < max_retries - 1:
                time.sleep(REQUEST_DELAY * 2)
    return None


def fetch_etf_list() -> list[dict]:
    """從證交所取得 ETF 清單基本資料"""
    print("正在取得 ETF 清單...")

    etfs = []
    for code in ETF_CODES:
        etf = fetch_etf_info(code)
        if etf:
            etfs.append(etf)
        time.sleep(REQUEST_DELAY)

    return etfs


def fetch_etf_info(code: str) -> dict | None:
    """從 Goodinfo 取得單一 ETF 基本資料"""
    url = f'https://goodinfo.tw/tw/StockDetail.asp?STOCK_ID={code}'
    resp = fetch_with_retry(url)

    if not resp:
        return {
            'code': code,
            'name': f'ETF {code}',
            'type': '股票型',
            'issuer': '未知',
            'dividendFrequency': '未知',
            'trackingIndex': '未知'
        }

    try:
        resp.encoding = 'utf-8'
        soup = BeautifulSoup(resp.text, 'html.parser')

        # 嘗試取得 ETF 名稱
        title = soup.find('title')
        name = code
        if title:
            match = re.search(r'(\d+)\s+(\S+)', title.text)
            if match:
                name = match.group(2)

        # 判斷配息頻率
        freq = '未知'
        div_table = soup.find('table', {'id': 'tblDetail'})
        if div_table:
            text = div_table.get_text()
            if '月配' in text:
                freq = '月配'
            elif '季配' in text:
                freq = '季配'
            elif '半年配' in text:
                freq = '半年配'
            elif '年配' in text:
                freq = '年配'

        return {
            'code': code,
            'name': name,
            'type': '股票型',
            'issuer': '未知',
            'dividendFrequency': freq,
            'trackingIndex': '未知'
        }
    except Exception as e:
        print(f"  解析 {code} 基本資料失敗: {e}")
        return None


def fetch_dividend_history(code: str) -> list[dict]:
    """從 Goodinfo 取得個股歷年股息"""
    print(f"  取得 {code} 配息紀錄...")

    url = f'https://goodinfo.tw/tw/StockDividendSchedule.asp?STOCK_ID={code}'
    resp = fetch_with_retry(url)

    if not resp:
        return []

    try:
        resp.encoding = 'utf-8'
        soup = BeautifulSoup(resp.text, 'html.parser')

        # 尋找配息表格
        tables = soup.find_all('table', class_='b1')
        if not tables:
            return []

        dividends = []
        for table in tables:
            rows = table.find_all('tr')
            for row in rows[1:]:  # 跳過標題列
                cells = row.find_all('td')
                if len(cells) >= 6:
                    try:
                        year_text = cells[0].get_text(strip=True)
                        year = int(re.search(r'\d+', year_text).group()) if re.search(r'\d+', year_text) else 0

                        ex_date = cells[1].get_text(strip=True)
                        payment_date = cells[2].get_text(strip=True)

                        cash_div = cells[3].get_text(strip=True)
                        cash_div = float(re.sub(r'[^\d.]', '', cash_div) or '0')

                        stock_div = cells[4].get_text(strip=True) if len(cells) > 4 else '0'
                        stock_div = float(re.sub(r'[^\d.]', '', stock_div) or '0')

                        yield_text = cells[5].get_text(strip=True) if len(cells) > 5 else '0'
                        yield_rate = float(re.sub(r'[^\d.]', '', yield_text) or '0')

                        if year > 2000 and cash_div > 0:
                            dividends.append({
                                'year': year,
                                'exDate': format_date(ex_date),
                                'paymentDate': format_date(payment_date),
                                'cashDividend': cash_div,
                                'stockDividend': stock_div,
                                'yieldAtEx': yield_rate
                            })
                    except (ValueError, AttributeError):
                        continue

        # 按年度排序（新到舊）
        dividends.sort(key=lambda x: x['year'], reverse=True)
        return dividends[:10]  # 只保留最近 10 筆

    except Exception as e:
        print(f"  解析 {code} 配息紀錄失敗: {e}")
        return []


def format_date(date_str: str) -> str:
    """將日期字串格式化為 YYYY-MM-DD"""
    # 嘗試解析各種日期格式
    patterns = [
        (r'(\d{4})/(\d{1,2})/(\d{1,2})', lambda m: f"{m.group(1)}-{m.group(2).zfill(2)}-{m.group(3).zfill(2)}"),
        (r'(\d{4})-(\d{1,2})-(\d{1,2})', lambda m: f"{m.group(1)}-{m.group(2).zfill(2)}-{m.group(3).zfill(2)}"),
        (r'(\d{3})/(\d{1,2})/(\d{1,2})', lambda m: f"{int(m.group(1))+1911}-{m.group(2).zfill(2)}-{m.group(3).zfill(2)}"),
    ]

    for pattern, formatter in patterns:
        match = re.search(pattern, date_str)
        if match:
            return formatter(match)

    return date_str


def fetch_upcoming_dividends(etf_list: list[dict], dividends_data: dict) -> list[dict]:
    """根據歷史資料推算近期除息資訊"""
    print("計算近期除息日程...")

    upcoming = []
    today = datetime.now()
    next_90_days = today + timedelta(days=90)

    for etf in etf_list:
        code = etf['code']
        history = dividends_data.get(code, [])

        if not history:
            continue

        # 取最近一次配息作為參考
        last_div = history[0]
        avg_dividend = sum(d['cashDividend'] for d in history[:4]) / min(len(history), 4)

        # 根據配息頻率推算下次除息日
        try:
            last_ex = datetime.strptime(last_div['exDate'], '%Y-%m-%d')

            freq = etf.get('dividendFrequency', '年配')
            if freq == '月配':
                delta = timedelta(days=30)
            elif freq == '季配':
                delta = timedelta(days=90)
            elif freq == '半年配':
                delta = timedelta(days=180)
            else:
                delta = timedelta(days=365)

            next_ex = last_ex
            while next_ex <= today:
                next_ex += delta

            if next_ex <= next_90_days:
                # 推算發放日（通常在除息日後 20-30 天）
                payment = next_ex + timedelta(days=25)

                upcoming.append({
                    'code': code,
                    'name': etf['name'],
                    'exDate': next_ex.strftime('%Y-%m-%d'),
                    'paymentDate': payment.strftime('%Y-%m-%d'),
                    'dividend': round(avg_dividend, 2)
                })
        except (ValueError, KeyError):
            continue

    # 按除息日排序
    upcoming.sort(key=lambda x: x['exDate'])
    return upcoming


def save_json(filename: str, data: dict | list):
    """儲存 JSON 檔案"""
    filepath = DATA_DIR / filename
    filepath.parent.mkdir(parents=True, exist_ok=True)

    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(f"已儲存: {filepath}")


def load_existing_json(filename: str) -> dict | list | None:
    """載入現有 JSON 檔案（用於失敗時保留舊資料）"""
    filepath = DATA_DIR / filename
    if filepath.exists():
        with open(filepath, 'r', encoding='utf-8') as f:
            return json.load(f)
    return None


def main():
    """主程式"""
    print("=" * 50)
    print("ETF 股息資料更新")
    print(f"執行時間: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 50)

    today = datetime.now().strftime('%Y-%m-%d')

    # 取得 ETF 清單
    etfs = fetch_etf_list()
    if not etfs:
        print("警告: 無法取得 ETF 清單，使用現有資料")
        existing = load_existing_json('etf-list.json')
        if existing:
            etfs = existing.get('etfs', [])

    # 取得配息紀錄
    dividends = {}
    for etf in etfs:
        code = etf['code']
        div_history = fetch_dividend_history(code)
        if div_history:
            dividends[code] = div_history
        time.sleep(REQUEST_DELAY)

    # 如果資料不足，保留舊資料
    if len(dividends) < len(etfs) * 0.5:
        print("警告: 取得配息資料不足，合併現有資料")
        existing = load_existing_json('dividends.json')
        if existing:
            for code, history in existing.items():
                if code not in dividends:
                    dividends[code] = history

    # 計算近期除息
    upcoming = fetch_upcoming_dividends(etfs, dividends)

    # 儲存資料
    save_json('etf-list.json', {
        'lastUpdated': today,
        'etfs': etfs
    })

    save_json('dividends.json', dividends)

    save_json('calendar.json', {
        'lastUpdated': today,
        'upcoming': upcoming
    })

    print("=" * 50)
    print(f"更新完成! ETF: {len(etfs)}, 配息紀錄: {len(dividends)}, 近期除息: {len(upcoming)}")
    print("=" * 50)


if __name__ == '__main__':
    main()
