"""Address and evidence rules shared by Korean hanok walking recommendations."""
import re


def walk_notes(query: str, count: int) -> tuple[str, ...]:
    if not re.search(r"한옥|고택", query) or not re.search(r"산책|걷기|걷고", query):
        return ()
    notes = []
    requested = re.search(r"(?<![0-9])([1-5])\s*곳", query)
    if requested and count < int(requested[1]):
        notes.append(f"요청한 {requested[1]}곳 중 한옥 후보 {count}곳을 찾았습니다.")
    if re.search(r"비\s*(?:오|가|내|오는)|우천|빗길|장마", query):
        notes.append("비를 피할 수 있는 구간과 당일 개방 여부는 방문 전에 확인해 주세요.")
    if re.search(r"조용|한적|고요|고즈넉", query):
        notes.append("실시간 혼잡도는 확인하지 못했어요. 시간대에 따라 붐빌 수 있어요.")
    return tuple(notes)


def road_key(text: str) -> str | None:
    # Only the catalog's explicit location field, never addresses in the prose.
    match = re.search(
        r"위치:\s*([^\s]+(?:시|도)\s+(?:[^\s]+\s+){1,4}?"
        r"[^\s]+(?:로|길)\s+\d+(?:-\d+)?)(?=$|[\s(,])", text,
    )
    return " ".join(match[1].split()) if match else None
