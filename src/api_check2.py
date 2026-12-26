"""Creators API の確認その2：Amazon本体に絞った検索と、取れる項目の確認。

公開リポジトリのログに残るので、商品名・価格などの中身は出さず、
件数と「その項目が入っていたか」だけを表示する。呼び出しは3回だけ。
"""
from __future__ import annotations

import sys
from collections import Counter

from creators_api import CreatorsAPIError, CreatorsClient, _find_items

FIELDS = [
    "itemInfo.title",
    "images.primary.medium",
    "offersV2.listings.availability",
    "offersV2.listings.condition",
    "offersV2.listings.isBuyBoxWinner",
    "offersV2.listings.merchantInfo",
    "offersV2.listings.price",
    "browseNodeInfo.websiteSalesRank",
]


def total(data: dict):
    for key in ("searchResult", "SearchResult"):
        b = data.get(key)
        if isinstance(b, dict):
            return b.get("totalResultCount") or b.get("TotalResultCount")
    return None


def search(client, merchant: str):
    payload = {
        "keywords": "ガンプラ",
        "searchIndex": "Hobbies",
        "merchant": merchant,
        "itemPage": 1,
        "itemCount": 10,
        "languagesOfPreference": ["ja_JP"],
        "resources": ["itemInfo.title"],
    }
    data = client._call("searchItems", payload)
    return data, _find_items(data)


def has(d, path):
    cur = d
    for part in path.split("."):
        if isinstance(cur, list):
            cur = cur[0] if cur else None
        if not isinstance(cur, dict):
            return False
        cur = cur.get(part)
    return cur not in (None, {}, [])


def main() -> int:
    c = CreatorsClient()
    asins = []
    for merchant in ("All", "Amazon"):
        try:
            data, items = search(c, merchant)
        except CreatorsAPIError as e:
            print(f"検索（販売元={merchant}）: 失敗 -> {str(e)[:400]}")
            continue
        print(f"検索（販売元={merchant}）: 総件数 {total(data)} / 1ページ目 {len(items)}件")
        if merchant == "Amazon":
            asins = [i.get("asin") or i.get("ASIN") for i in items]
    if not asins:
        print("Amazon本体の検索結果が取れなかったので、項目の確認は省略")
        return 1
    try:
        data = c._call("getItems", {
            "itemIds": asins[:10], "itemIdType": "ASIN",
            "languagesOfPreference": ["ja_JP"], "resources": FIELDS,
        })
    except CreatorsAPIError as e:
        print(f"項目の確認: 失敗 -> {str(e)[:400]}")
        return 1
    items = _find_items(data)
    print(f"項目の確認（{len(items)}件中、その項目が入っていた件数）:")
    for f in FIELDS + ["offersV2.listings.price.savingBasis"]:
        print(f"  {f}: {sum(has(i, f) for i in items)}")
    merchants = Counter()
    for i in items:
        for l in ((i.get("offersV2") or {}).get("listings") or []):
            merchants[((l.get("merchantInfo") or {}).get("name")) or "?"] += 1
    print("出品の販売元（件数）:", dict(merchants))
    print("1件目のキー構成:", sorted(items[0].keys()) if items else None)
    if items and items[0].get("offersV2"):
        l = (items[0]["offersV2"].get("listings") or [{}])[0]
        print("出品データのキー構成:", sorted(l.keys()), "/ price:", sorted((l.get("price") or {}).keys()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
