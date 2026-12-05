"""The in-system documentation. It is open to everyone and holds no personal records."""
from pathlib import Path

from django.shortcuts import render

PROMPTS_FILE = Path(__file__).resolve().parent / "prompts.txt"


def load_prompts():
    """Read prompts.txt. A line starting with @@@ begins a prompt: number | attachment note."""
    prompts, current = [], None
    for line in PROMPTS_FILE.read_text(encoding="utf-8").split("\n"):
        if line.startswith("@@@ "):
            number, _, note = line[4:].partition("|")
            current = {"number": number.strip(), "note": note.strip(), "lines": []}
            prompts.append(current)
        elif current is not None:
            current["lines"].append(line)
    for prompt in prompts:
        prompt["text"] = "\n".join(prompt["lines"]).strip("\n")
    return prompts


def introduction(request):
    return render(request, "portal/about/introduction.html", {"page": "introduction"})


def functionalities(request):
    return render(request, "portal/about/functionalities.html", {"page": "functionalities"})


def scope(request):
    return render(request, "portal/about/scope.html", {"page": "scope"})


def prompts(request):
    return render(request, "portal/about/prompts.html",
                  {"page": "prompts", "prompts": load_prompts()})
