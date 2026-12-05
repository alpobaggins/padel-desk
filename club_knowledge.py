from pathlib import Path
import re


def _table(path: Path) -> list[list[str]]:
    rows = (line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("|"))
    return [[cell.strip() for cell in row.strip("|").split("|")] for row in rows][2:]


def _answer(question: str, answer: str) -> dict:
    body, marker, _ = answer.partition("[Оставить корпоративную заявку](#corporate)")
    result = {"title": question.strip(), "body": body.strip()}
    if marker:
        result["action"] = {"value": "start:corporate", "label": "Оставить корпоративную заявку"}
    return result


class ClubKnowledge:
    def __init__(self, path: Path):
        self.services = [
            {"title": name, "price": price, "body": conditions}
            for name, price, conditions in _table(path / "services.md")
        ]
        faq_text = (path / "faq.md").read_text(encoding="utf-8")
        self.faq = {}
        for section in re.split(r"^## ", faq_text, flags=re.MULTILINE)[1:]:
            category, _, questions = section.partition("\n")
            self.faq[category.strip()] = [
                _answer(question, answer)
                for question, _, answer in (
                    item.partition("\n")
                    for item in re.split(r"^### ", questions, flags=re.MULTILINE)[1:]
                )
            ]
        for category, question, answer in _table(path / "rules.md"):
            self.faq[category].append({"title": question, "body": answer})
