"""X告知の下書きと、その日の数字を dist/x.json に書く（GitHub Pagesで公開され、定例作業が読む）。

  python tools/make_post.py today.txt --prev data/state/daily/前回.json --out dist/x.json

告知を出すのは（2026-12-25 マスター決定、2026-12-27 API版で売れ筋の基準をランキングに変更）:
- 前回の記録が前日のもの（日があいていない）で、
- 今日の新着（入荷・再入荷）に、売れ筋（売れ筋ランキング HOT_RANK 位以内）が1点以上ある日だけ
文面の型は 2026-11-28 マスター承認の型（「1か月でN点以上購入」を「売れ筋N位」に置き換え）。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
from make_real import parse  # noqa: E402
from render import HOT_RANK, short_title  # noqa: E402

SITE = "https://limo-hrih.github.io/no-tenbai/"


def x_name(t: str) -> str:
    s = short_title(t)
    s = re.sub(r"\s*\[[^\]]*\]", "", s)
    s = re.sub(r"色分け済み|プラモデル|プラモ|BANDAI SPIRITS|\(バンダイ\s?スピリッツ\)", "", s)
    s = re.sub(r"\s*[（(][^）)]*[）)]\s*$", "", s)
    s = re.sub(r"\s{2,}", " ", s).strip(" 　-・")
    return s[:40] or t[:40]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("today")
    ap.add_argument("--prev", required=True)
    ap.add_argument("--out", default=str(ROOT / "dist" / "x.json"))
    args = ap.parse_args()

    head = Path(args.today).read_text(encoding="utf-8").split("\n", 1)[0]
    today = re.match(r"#\s*(\d{4}-\d{2}-\d{2})", head).group(1)
    prev_date = Path(args.prev).stem
    gap_ok = prev_date == (date.fromisoformat(today) - timedelta(days=1)).isoformat()
    extra_file = ROOT / "data" / "api_extra.json.real"
    extra = json.loads(extra_file.read_text(encoding="utf-8")) if extra_file.exists() else {}

    rows = [r for r in parse(Path(args.today)) if r["amazon"]]
    for r in rows:
        r["rank"] = (extra.get(r["asin"]) or {}).get("rank")
        r["off"] = round((1 - r["amazon"] / r["lp"]) * 100) if r["lp"] else None
    prev = set(json.loads(Path(args.prev).read_text()))
    older = set()
    for f in (ROOT / "data" / "state" / "daily").glob("*.json"):
        if f.stem < today:
            older |= set(json.loads(f.read_text()))
    new = [r for r in rows if r["asin"] not in prev]
    restock = [r for r in new if r["asin"] in older]
    selling = lambda r: r["rank"] is not None and r["rank"] <= HOT_RANK
    key = lambda r: (r["rank"], -(r["off"] or 0))
    new_hot = sorted([r for r in new if selling(r)], key=key)
    gone = len(prev - {r["asin"] for r in rows})

    post = gap_ok and bool(new_hot)
    text = None
    hero = new_hot[0] if new_hot else None
    if hero:
        yen = lambda n: f"¥{n:,}"
        if len(new_hot) == 1:
            label = "再入荷" if hero["asin"] in older else "入荷"
            lines = [f"【Amazonに{label}】", f"{x_name(hero['title'])} {yen(hero['amazon'])}"]
        else:
            lines = [f"【Amazonに入荷】{x_name(hero['title'])} ほか{len(new) - 1}点"]
        picks = [r for r in new_hot[1:]]
        for r in sorted([r for r in rows if selling(r)], key=key):
            if len(picks) >= 4:
                break
            if r is not hero and r not in picks:
                picks.append(r)
        lines += ["", "いまAmazonで売れてるガンプラ"]
        for r in picks[:4]:
            off = f"／{r['off']}%オフ" if r["off"] and r["off"] >= 10 else ""
            lines.append(f"・{x_name(r['title'])} {yen(r['amazon'])}（売れ筋{r['rank']:,}位{off}）")
        lines += ["", f"今日Amazon本体で買えるガンプラ{len(rows)}点の一覧▼", SITE, "#ガンプラ"]
        text = "\n".join(lines)

    out = {
        "date": today, "prev_date": prev_date, "gap_ok": gap_ok,
        "n_amazon": len(rows), "n_new": len(new), "n_restock": len(restock), "n_newcomer": len(new) - len(restock),
        "n_gone": gone, "n_new_hot": len(new_hot),
        "hero": ({"name": x_name(hero["title"]), "price": hero["amazon"], "rank": hero["rank"],
                  "restock": hero["asin"] in older} if hero else None),
        "post": post, "text": text, "site": SITE,
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"告知: {'出す' if post else '出さない'}（前回 {prev_date}、日があいていない={gap_ok}、新着 {len(new)}点・うち売れ筋 {len(new_hot)}点）")


if __name__ == "__main__":
    main()
