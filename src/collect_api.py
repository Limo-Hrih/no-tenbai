"""Creators API で「Amazon.co.jp本体が売っているガンプラ」を集める（tools/collect_amazon.js のAPI版）。

  python src/collect_api.py --date 2026-12-27 --out today.txt

出力は collect_amazon.js と同じ1行1商品の形（tools/make_real.py がそのまま読む）:
  ASIN|Amazon価格|参考価格|マケプレ価格|マケプレ件数|画像ID|過去1か月の購入数|残り点数|商品名
- 購入数はAPIでは取れないので空。代わりに売れ筋ランキングを data/api_extra.json.real に書く
  （APIが返した商品URLも一緒に。URLのパラメータは書き換えない＝規約）
- 価格・商品名などのAmazonのデータはリポジトリにコミットしない（today.txt と *.real は .gitignore 済み）
- 保存してよいASINの一覧だけを data/state/catalog_asins.json に貯めて、検索に出ない商品も毎日照会する
- 公開リポジトリのActionsのログに残るので、標準出力には件数だけを出す
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from creators_api import CreatorsAPIError, CreatorsClient, _find_items  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "data" / "state"
CATALOG = STATE / "catalog_asins.json"

QUERIES = ["ガンプラ", "ガンダム プラモデル", "HG ガンダム", "MG ガンダム", "RG ガンダム",
           "ENTRY GRADE ガンダム", "SDガンダム", "PG ガンダム"]
MAX_PAGES = 10
RESOURCES = [
    "itemInfo.title",
    "images.primary.medium",
    "browseNodeInfo.websiteSalesRank",
    "offersV2.listings.availability",
    "offersV2.listings.condition",
    "offersV2.listings.isBuyBoxWinner",
    "offersV2.listings.merchantInfo",
    "offersV2.listings.price",
]

KIT = re.compile(r"(HG|RG|MG|PG|EG|ENTRY GRADE|SD|BB戦士|MGSD|RE/100|FULL MECHANICS|1/144|1/100|1/60|ガンプラ)", re.I)
GUNDAM = re.compile(r"ガンダム|GUNDAM|ガンプラ|ザク|シャア|ジム|ゲルググ|ドム|グフ|サザビー|ジオン|ユニコーン|バルバトス|エアリアル"
                    r"|GQuuuuuuX|ストライク|フリーダム|ウイング|ゼータ|ガンキャノン|ガンタンク|SDW HEROES", re.I)
NOT_KIT = re.compile(r"ASSEMBLE|デカール|マーカー|ニッパー|ヤスリ|塗料|スタンド|アクションベース|カード|30MM|30MS|30MF|30MP"
                     r"|ウエハース|フィギュア|ROBOT魂|超合金|METAL BUILD|一番くじ|LED|オプションパーツ|ボールチェーン"
                     r"|キーチェーン|メガハウス|MegaHouse|食玩|チューインガム|ガム|CONVERGE|ウエハー|BOX販売|\(× ?\d+\)", re.I)
BRAND_PREFIX = re.compile(r"^BANDAI SPIRITS\s*\(バンダイ\s?スピリッツ\)\s*")
GONE = {"OUT_OF_STOCK", "UNAVAILABLE", "DISCONTINUED"}


def is_kit(title: str) -> bool:
    return bool(KIT.search(title) and GUNDAM.search(title) and not NOT_KIT.search(title))


def money(obj) -> int | None:
    if not obj:
        return None
    m = obj.get("money", obj)
    amt = m.get("amount")
    return int(round(float(amt))) if amt is not None else None


def parse_item(it: dict) -> dict | None:
    asin = it.get("asin") or it.get("ASIN")
    title = ((it.get("itemInfo") or {}).get("title") or {}).get("displayValue") or ""
    if not asin or not title:
        return None
    title = BRAND_PREFIX.sub("", title.strip())
    url = (((it.get("images") or {}).get("primary") or {}).get("medium") or {}).get("url") or ""
    m = re.search(r"images/I/([^.]+)", url)
    img = m.group(1) if m else ""
    rk = ((it.get("browseNodeInfo") or {}).get("websiteSalesRank") or {})
    amz = lp = mkt = left = None
    for lst in ((it.get("offersV2") or {}).get("listings") or []):
        cond = ((lst.get("condition") or {}).get("value") or "New")
        if cond.lower() != "new":
            continue
        price = money(lst.get("price"))
        if price is None:
            continue
        av = lst.get("availability") or {}
        if (av.get("type") or "").upper() in GONE:
            continue
        name = ((lst.get("merchantInfo") or {}).get("name") or "")
        basis = (lst.get("price") or {}).get("savingBasis")
        if name.startswith("Amazon"):
            amz = price if amz is None else min(amz, price)
            lp = lp or money(basis)
            mm = re.search(r"残り\s*(\d+)\s*点", av.get("message") or "")
            left = int(mm.group(1)) if mm else left
        else:
            mkt = price if mkt is None else min(mkt, price)
            lp = lp or money(basis)
    return dict(asin=asin, title=title[:80], img=img, amz=amz, lp=lp, mkt=mkt, left=left,
                url=it.get("detailPageURL"), rank=rk.get("salesRank"),
                rank_label=rk.get("displayName") or rk.get("contextFreeName"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True, help="データの日付（日本時間 YYYY-MM-DD）")
    ap.add_argument("--time", default="", help="ヘッダーに書く時刻 HH:MM")
    ap.add_argument("--out", default=str(ROOT / "today.txt"))
    args = ap.parse_args()

    c = CreatorsClient()
    found: dict[str, dict] = {}
    calls = 0
    for q in QUERIES:
        for page in range(1, MAX_PAGES + 1):
            try:
                data = c._call("searchItems", {
                    "keywords": q, "searchIndex": "Hobbies", "itemPage": page, "itemCount": 10,
                    "languagesOfPreference": ["ja_JP"], "resources": RESOURCES,
                })
            except CreatorsAPIError as e:
                msg = str(e)
                if "HTTP 429" in msg:
                    raise
                print(f"検索の打ち切り（{QUERIES.index(q) + 1}番目のキーワード、{page}ページ目）: {msg.split(':', 1)[0]}")
                break
            calls += 1
            items = _find_items(data)
            for it in items:
                r = parse_item(it)
                if r and is_kit(r["title"]):
                    found.setdefault(r["asin"], r)
            if len(items) < 10:
                break

    # 検索に出なかった既知のASIN（過去に記録したもの）も照会する。売り切れの名前・画像もここで取れる
    known = set(json.loads(CATALOG.read_text())) if CATALOG.exists() else set()
    for f in (STATE / "daily").glob("*.json"):
        known |= set(json.loads(f.read_text()))
    rest = sorted(known - set(found))
    for i in range(0, len(rest), 10):
        try:
            data = c._call("getItems", {
                "itemIds": rest[i:i + 10], "itemIdType": "ASIN",
                "languagesOfPreference": ["ja_JP"], "resources": RESOURCES,
            })
        except CreatorsAPIError as e:
            if "HTTP 429" in str(e):
                raise
            print(f"照会の失敗（{i // 10 + 1}組目）: {str(e).split(':', 1)[0]}")
            continue
        calls += 1
        for it in _find_items(data):
            r = parse_item(it)
            if r and is_kit(r["title"]):
                found.setdefault(r["asin"], r)

    rows = sorted(found.values(), key=lambda r: r["asin"])
    lines = [f"# {args.date} {args.time} JST (Creators API)".rstrip()]
    for r in rows:
        lines.append("|".join([r["asin"], str(r["amz"] or ""), str(r["lp"] or ""), str(r["mkt"] or ""),
                               "1" if r["mkt"] else "0", r["img"], "", str(r["left"] or ""), r["title"]]))
    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    extra = {r["asin"]: {"url": r["url"], "rank": r["rank"], "rank_label": r["rank_label"]} for r in rows}
    (ROOT / "data" / "api_extra.json.real").write_text(json.dumps(extra, ensure_ascii=False), encoding="utf-8")
    CATALOG.parent.mkdir(parents=True, exist_ok=True)
    CATALOG.write_text(json.dumps(sorted(known | set(found)), indent=0))

    amz = [r for r in rows if r["amz"]]
    ranks = sorted(r["rank"] for r in amz if r["rank"])
    print(f"API呼び出し {calls}回 / ガンプラ {len(rows)}点 / うちAmazon本体の販売 {len(amz)}点"
          f" / 参考価格あり {sum(1 for r in amz if r['lp'])}点 / 残り点数あり {sum(1 for r in amz if r['left'])}点")
    if ranks:
        q = lambda f: ranks[min(len(ranks) - 1, int(len(ranks) * f))]
        print(f"Amazon本体の販売分の売れ筋ランキング: 最上位 {ranks[0]} / 上位25% {q(.25)} / 中央 {q(.5)} / 下位25% {q(.75)}"
              f" / 5000位以内 {sum(1 for x in ranks if x <= 5000)}点")
    return 0


if __name__ == "__main__":
    sys.exit(main())
