from pathlib import Path
import re


def _table(path: Path) -> list[list[str]]:
    rows = (line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("|"))
    return [[cell.strip() for cell in row.strip("|").split("|")] for row in rows][2:]


def _answer(question: str, answer: str, destinations: dict) -> dict:
    link = re.search(r"\n+\[([^\n\]]+)\]\(#(corporate|services|trial|lead)\)\s*$", answer)
    body = answer[:link.start()] if link else answer
    result = {"title": question.strip(), "body": body.strip()}
    if link:
        result["action"] = {"value": destinations[link[2]], "label": link[1]}
    return result


class ClubKnowledge:
    def __init__(self, path: Path):
        self.services = [
            {"title": name, "price": price, "body": conditions, **({"coach_guidance": guidance} if guidance else {})}
            for name, price, conditions, guidance in _table(path / "services.md")
        ]
        trial = next(index for index, item in enumerate(self.services) if item["title"] == "Пробное индивидуальное занятие")
        destinations = {"corporate": "start:corporate", "services": "services", "trial": f"start:{trial}", "lead": "lead"}
        for service in self.services:
            if service["title"] == "Индивидуальная тренировка":
                russian, spanish = re.fullmatch(r"(.+) с российским тренером, (.+) с испанским тренером", service["price"]).groups()
                service["rates"] = [
                    {"label": "Российский тренер", "price": russian},
                    {"label": "Испанский тренер", "price": spanish},
                ]
        faq_text = (path / "faq.md").read_text(encoding="utf-8")
        self.faq = {}
        for section in re.split(r"^## ", faq_text, flags=re.MULTILINE)[1:]:
            category, _, questions = section.partition("\n")
            self.faq[category.strip()] = [
                _answer(question, answer, destinations)
                for question, _, answer in (
                    item.partition("\n")
                    for item in re.split(r"^### ", questions, flags=re.MULTILINE)[1:]
                )
            ]
        for category, question, answer in _table(path / "rules.md"):
            self.faq[category].append({"title": question, "body": answer})
