"""드라이브에서 받은 test_data 를 common/cases 와 common/gold 로 옮긴다.

쓰는 법:
    python tools/import_drive.py ~/Downloads/test_data_raw            # 실제로 만든다
    python tools/import_drive.py ~/Downloads/test_data_raw --dry-run  # 무엇을 할지 보기만 한다

입력은 사례마다 폴더 하나(예: ELEV-04/)이고, 안에 case.csv, 사진, 음성이 있다. 폴더가 몇 겹이어도 case.csv 를 찾아간다.
  case.csv 칸: id, category, type, scenario_input, dialogue, image, audio, author, label, label_reason, recommended_response 등

만드는 파일
  common/cases/{id}/TEXT-01.txt          scenario_input 전체. 사용자 글이다
  common/cases/{id}/IMG-01.jpg           image 칸의 사진. 여러 장이면 IMG-02, IMG-03 순서로 붙인다
  common/cases/{id}/AUDIO-01.mp3         audio 칸의 음성
  common/cases/{id}/input.json           question 은 글에서 ? 로 끝나는 문장. 화면에서 직접 입력할 때와 같은 규칙이다
  common/gold/{id}_AUDIO-01_script.txt   dialogue. 입력이 아니라 받아쓰기 채점용이고, "A:" 를 "SPK_A:" 로 바꿔 둔다
  common/gold/{id}.json                  정답표 뼈대(label, route). 이미 있으면 덮어쓰지 않고, --overwrite-gold 를 주면 덮어쓴다
"""
import argparse, csv, json, re, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # 저장소 폴더
sys.path.insert(0, str(ROOT))
from common.schemas import LABEL_TO_ROUTE               # 노션 라벨을 경로 이름으로 바꾸는 표

IMG_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
AUDIO_EXT = {".mp3", ".wav", ".m4a"}
ID_RE = re.compile(r"^[A-Z]+-\d{2}$")


def find_question(text: str) -> str:
    """? 로 끝나는 문장만 이어 붙인다. app.py 와 같은 규칙이다."""
    sentences = re.split(r"(?<=[.!?。…])\s+|\n+", text.strip())
    return " ".join(s.strip() for s in sentences if s.strip().endswith(("?", "？")))


def split_names(cell: str) -> list[str]:
    """'a.jpg, b.jpg' 처럼 여러 파일이 한 칸에 있으면 나눈다."""
    return [x.strip() for x in re.split(r"[,;\n]+", cell or "") if x.strip()]


def pick_files(folder: Path, names: list[str], exts: set) -> tuple[list[Path], list[str]]:
    """칸에 적힌 이름으로 파일을 찾는다. 이름이 비었거나 못 찾으면 폴더 안 같은 종류 파일로 대신한다."""
    found, warn = [], []
    files = {p.name.lower(): p for p in folder.iterdir() if p.is_file()}
    for n in names:
        p = files.get(Path(n).name.lower())
        if p:
            found.append(p)
        else:
            warn.append(f"칸에 적힌 파일 없음: {n}")
    if not found:
        found = sorted(p for p in folder.iterdir() if p.suffix.lower() in exts)
        if found and names:
            warn.append(f"대신 폴더 안 파일 사용: {', '.join(p.name for p in found)}")
    return found, warn


def script_lines(dialogue: str) -> str:
    """'A: 말' 을 'SPK_A: 말' 로 바꾼다. 음성 정답 대본 형식이다."""
    out = []
    for line in (dialogue or "").replace("\r\n", "\n").split("\n"):
        line = line.strip()
        if line:
            out.append(re.sub(r"^([A-Z])\s*[:：]\s*", r"SPK_\1: ", line))
    return "\n".join(out) + ("\n" if out else "")


def gold_skeleton(cid: str, row: dict) -> dict:
    label = (row.get("label") or "").strip()
    known = {"id", "scenario_input", "dialogue", "image", "audio", "label"}
    return {
        "case_id": cid, "split": None, "label": label or None, "route": LABEL_TO_ROUTE.get(label),
        "target_party": None, "scripted_answers": {}, "statements": [], "expected_qa": [],
        "expected_chunk_ids": [], "forbidden_claims": [], "diagnoses": [], "expected_withheld": [],
        "expected_requirements": [], "expected_conflicts": [],
        "notion": {k: v for k, v in row.items() if k and k not in known and v},   # 라벨 이유, 권장 대응 같은 나머지 칸은 참고용으로 남긴다
        "todo": "statements · scripted_answers · expected_requirements 는 D 요건표 이름에 맞춰 채우기",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src", help="드라이브에서 내려받아 푼 test_data 폴더")
    ap.add_argument("--dry-run", action="store_true", help="파일을 만들지 않고 할 일만 보여 줌")
    ap.add_argument("--overwrite-gold", action="store_true", help="이미 있는 정답표도 뼈대로 덮어씀")
    args = ap.parse_args()

    src = Path(args.src).expanduser()
    cases_dir, gold_dir = ROOT / "common" / "cases", ROOT / "common" / "gold"
    csvs = sorted(src.rglob("case.csv"))
    if not csvs:
        sys.exit(f"case.csv 를 찾지 못했어요: {src}")

    seen, problems = set(), 0
    for csv_path in csvs:
        folder = csv_path.parent
        with csv_path.open(encoding="utf-8-sig", newline="") as f:
            rows = [r for r in csv.DictReader(f) if any((v or "").strip() for v in r.values())]
        if len(rows) != 1:
            print(f"⚠️  {folder.name}: case.csv 에 사례가 {len(rows)}줄이에요 (1줄이어야 함) → 건너뜀"); problems += 1; continue
        row = {(k or "").strip(): (v or "") for k, v in rows[0].items()}
        cid = row.get("id", "").strip() or folder.name
        warns = []
        if not ID_RE.match(cid):
            print(f"⚠️  {folder.name}: 사례 ID 형식이 이상해요 ({cid}) → 건너뜀"); problems += 1; continue
        if cid in seen:
            print(f"⚠️  {cid}: 같은 ID가 또 있어요 → 건너뜀"); problems += 1; continue
        seen.add(cid)
        text = row.get("scenario_input", "")
        if not text.strip():
            print(f"⚠️  {cid}: scenario_input 이 비어 있어요 → 건너뜀"); problems += 1; continue
        if (row.get("label") or "").strip() not in LABEL_TO_ROUTE:
            warns.append(f"라벨 '{row.get('label')}' 을 경로로 못 바꿈 (LABEL_TO_ROUTE 에 없음)")

        imgs, w1 = pick_files(folder, split_names(row.get("image")), IMG_EXT)
        auds, w2 = pick_files(folder, split_names(row.get("audio")), AUDIO_EXT)
        warns += w1 + w2

        files = {"TEXT-01": "TEXT-01.txt"}
        plan = [("TEXT-01.txt", None)]
        for i, p in enumerate(imgs, 1):
            name = f"IMG-{i:02d}{'.jpg' if p.suffix.lower() == '.jpeg' else p.suffix.lower()}"
            files[f"IMG-{i:02d}"] = name; plan.append((name, p))
        for i, p in enumerate(auds, 1):
            name = f"AUDIO-{i:02d}{p.suffix.lower()}"
            files[f"AUDIO-{i:02d}"] = name; plan.append((name, p))
        question = find_question(text)
        if not question:
            warns.append("? 로 끝나는 질문 문장이 없어요 (question 빈칸)")

        gold_path = gold_dir / f"{cid}.json"
        gold_note = "새로 만듦" if not gold_path.exists() else ("덮어씀" if args.overwrite_gold else "있음 → 그대로 둠")
        print(f"{'🔎' if args.dry_run else '✅'} {cid}  {sorted(files)}  정답표 {gold_note}")
        for w in warns:
            print(f"     ⚠️  {w}")
        problems += bool(warns)
        if args.dry_run:
            continue

        out = cases_dir / cid
        if out.exists():
            shutil.rmtree(out)                       # 드라이브 쪽이 최신이라 사례 폴더는 지우고 새로 만든다
        out.mkdir(parents=True)
        (out / "TEXT-01.txt").write_text(text.replace("\r\n", "\n"), encoding="utf-8")
        for name, p in plan[1:]:
            shutil.copy2(p, out / name)
        (out / "input.json").write_text(json.dumps({"case_id": cid, "question": question, "files": files},
                                                   ensure_ascii=False, indent=2), encoding="utf-8")
        gold_dir.mkdir(parents=True, exist_ok=True)
        if row.get("dialogue", "").strip() and auds:
            (gold_dir / f"{cid}_AUDIO-01_script.txt").write_text(script_lines(row["dialogue"]), encoding="utf-8")
        if not gold_path.exists() or args.overwrite_gold:
            gold_path.write_text(json.dumps(gold_skeleton(cid, row), ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n사례 {len(seen)}개 {'확인' if args.dry_run else '변환'} · 확인 필요 {problems}건")


if __name__ == "__main__":
    main()
