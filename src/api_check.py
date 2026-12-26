"""Creators API の疎通確認（1回だけ getItems を呼ぶ）。

公開リポジトリのログに残るので、商品名・価格などの中身は出さず、
「認証が通ったか」「APIの返事（ステータスとエラー種別）」「取れた件数」だけを表示する。
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

from creators_api import API_BASE, MARKETPLACE, CreatorsAPIError, CreatorsClient, _find_items

TEST_ASIN = "B00067YY2M"


def main() -> int:
    client = CreatorsClient()
    try:
        auth = client._auth_header()
    except CreatorsAPIError as e:
        print(f"認証: 失敗 -> {e}")
        return 1
    print(f"認証: OK（version {client.version}）")

    payload = {
        "partnerTag": client.partner_tag,
        "marketplace": MARKETPLACE,
        "itemIds": [TEST_ASIN],
        "itemIdType": "ASIN",
        "resources": ["itemInfo.title"],
    }
    req = urllib.request.Request(
        f"{API_BASE}/getItems",
        data=json.dumps(payload).encode(),
        headers={"Authorization": auth, "Content-Type": "application/json", "x-marketplace": MARKETPLACE},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode())
            print(f"getItems: HTTP {resp.status}（成功）")
            print(f"取れた件数: {len(_find_items(data))}")
            errs = data.get("errors") or data.get("Errors")
            if errs:
                print("付随エラー:", [e.get("code") or e.get("Code") for e in errs])
            for k, v in resp.headers.items():
                if "limit" in k.lower() or "rate" in k.lower():
                    print(f"header {k}: {v}")
            return 0
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:500]
        print(f"getItems: HTTP {e.code}")
        print(f"返事: {body}")
        for k, v in e.headers.items():
            if "limit" in k.lower() or "rate" in k.lower() or k.lower() == "retry-after":
                print(f"header {k}: {v}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
