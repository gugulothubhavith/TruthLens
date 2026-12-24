"""
Media-literacy quiz & worksheet generator (plan §9)
===================================================
Turns a topic and/or a set of trending claims into classroom-ready material:
multiple-choice quizzes (with answer keys + skill tags) and short-answer
worksheets.

Primary path uses NVIDIA NIM (Nemotron/Llama). A rich algorithmic fallback makes
the whole thing work — and testable — with no API key.
"""

from __future__ import annotations

import logging
from typing import List, Dict, Optional

from utils import nvidia_gateway as nv

logger = logging.getLogger("TruthLensAI.QuizGen")

# A bank of general media-literacy MCQs (used to fill / when no claims given).
_BANK: List[Dict] = [
    {
        "question": "What is 'lateral reading'?",
        "options": [
            "Reading an article slowly, line by line",
            "Leaving a site to check what other independent sources say about it",
            "Reading only the headline and sharing",
            "Reading comments to judge credibility",
        ],
        "answer_index": 1,
        "explanation": "Fact-checkers verify a source by leaving it and checking independent sources — not by staying on the page.",
        "skill": "verification",
    },
    {
        "question": "Which is the strongest signal that a news site is trustworthy?",
        "options": [
            "It has lots of ads and pop-ups",
            "It names authors, cites primary sources, and issues corrections",
            "The headline is in ALL CAPS",
            "It confirms what you already believe",
        ],
        "answer_index": 1,
        "explanation": "Named authorship, primary sourcing, and a corrections policy are hallmarks of credible journalism.",
        "skill": "source evaluation",
    },
    {
        "question": "A photo triggers strong outrage and urges you to 'share before it's deleted'. What should you do first?",
        "options": [
            "Share immediately so others see it",
            "Reverse-image-search it and check the date and origin",
            "Trust it because it looks real",
            "Add your own caption and repost",
        ],
        "answer_index": 1,
        "explanation": "Urgency + outrage is a manipulation pattern. Reverse image search and checking origin/date expose recycled or fake images.",
        "skill": "image verification",
    },
    {
        "question": "What is a 'deepfake'?",
        "options": [
            "A very deep investigative article",
            "Synthetic media (image/audio/video) generated or altered by AI to look real",
            "A website hidden on the dark web",
            "A type of clickbait headline",
        ],
        "answer_index": 1,
        "explanation": "Deepfakes are AI-synthesised or manipulated media; check provenance (e.g. C2PA Content Credentials) and look for artifacts.",
        "skill": "synthetic media",
    },
    {
        "question": "An 'echo chamber' mainly causes which problem?",
        "options": [
            "Slower internet speeds",
            "You mostly see views that confirm your own, reducing exposure to counter-evidence",
            "Too many fact-checks",
            "Better source diversity",
        ],
        "answer_index": 1,
        "explanation": "Echo chambers narrow the evidence you see; deliberately seeking disconfirming sources counteracts them.",
        "skill": "bias awareness",
    },
    {
        "question": "Why check the publication date of an article before sharing it as current news?",
        "options": [
            "Old, real stories are often recycled as if they are happening now",
            "Dates make articles look more official",
            "It is required by law",
            "Newer articles are always less accurate",
        ],
        "answer_index": 0,
        "explanation": "Recycling genuine old stories out of context is one of the most common misinformation tactics.",
        "skill": "context",
    },
    {
        "question": "Which is a hallmark of satire mistaken for real news?",
        "options": [
            "A clear corrections policy",
            "An 'About' page stating the content is humorous/fictional",
            "Multiple named expert sources",
            "Links to primary documents",
        ],
        "answer_index": 1,
        "explanation": "Satire sites usually disclose their nature on their About page; sharing satire as fact spreads misinformation.",
        "skill": "source evaluation",
    },
    {
        "question": "A statistic is shared with no source. What is the best response?",
        "options": [
            "Believe it if the number is specific",
            "Look for the original study or dataset behind the number",
            "Assume it is true because it is precise",
            "Share it with a question mark",
        ],
        "answer_index": 1,
        "explanation": "Specific-looking numbers are not evidence; trace claims back to the primary source.",
        "skill": "primary sources",
    },
]


def _from_claim(claim: str) -> List[Dict]:
    c = claim.strip()
    short = (c[:80] + "…") if len(c) > 80 else c
    return [
        {
            "question": f'A post claims: "{short}". What is the BEST first step before sharing it?',
            "options": [
                "Share it if it matches your views",
                "Check whether independent, reputable sources report the same thing",
                "Trust it because it has many likes/shares",
                "Assume it is false because it is online",
            ],
            "answer_index": 1,
            "explanation": "Lateral reading — verifying against independent reputable sources — is the strongest first move.",
            "skill": "verification",
        },
        {
            "question": f'Which would be the biggest red flag that "{short}" is misinformation?',
            "options": [
                "Emotional, urgent wording designed to make you react and share",
                "A clear date and named, citable sources",
                "A neutral, measured tone",
                "Links to primary documents",
            ],
            "answer_index": 0,
            "explanation": "Emotional/urgent framing is a classic manipulation signal; sourcing and neutral tone are credibility signals.",
            "skill": "red flags",
        },
    ]


def _generate_algorithmic(topic: str, claims: List[str], n: int) -> List[Dict]:
    out: List[Dict] = []
    for claim in claims:
        out.extend(_from_claim(claim))
        if len(out) >= n:
            break
    # fill from the general bank
    i = 0
    while len(out) < n and i < len(_BANK):
        out.append(dict(_BANK[i]))
        i += 1
    return out[:n]


_PROMPT = (
    "You are a media-literacy teacher. Create {n} multiple-choice questions to help students "
    "spot misinformation{about}. Each question has exactly 4 options and one correct answer.\n"
    "Return ONLY a JSON array; each item: "
    '{{"question": str, "options": [4 strings], "answer_index": 0-3, '
    '"explanation": str, "skill": str}}.'
)


def _generate_nvidia(topic: str, claims: List[str], n: int) -> Optional[List[Dict]]:
    about = ""
    if topic:
        about += f" about: {topic}"
    if claims:
        about += " using these real claims: " + " | ".join(c[:120] for c in claims[:5])
    data = nv.chat_json(
        [
            {"role": "system", "content": "You create rigorous, fair media-literacy quizzes. Return strict JSON only."},
            {"role": "user", "content": _PROMPT.format(n=n, about=about)},
        ],
        model="GENERAL", temperature=0.4, max_tokens=1800,
    )
    if isinstance(data, list) and data and all(isinstance(x, dict) and "question" in x for x in data):
        cleaned = []
        for x in data:
            opts = x.get("options") or []
            if len(opts) < 2:
                continue
            ai = int(x.get("answer_index", 0))
            cleaned.append({
                "question": str(x["question"]),
                "options": [str(o) for o in opts[:4]],
                "answer_index": max(0, min(ai, len(opts) - 1)),
                "explanation": str(x.get("explanation", "")),
                "skill": str(x.get("skill", "media literacy")),
            })
        return cleaned or None
    return None


def generate_quiz(topic: str = "", claims: Optional[List[str]] = None,
                  num_questions: int = 5, include_answers: bool = True, *, allow_nvidia: bool = True) -> Dict:
    """Generate a media-literacy MCQ quiz (NVIDIA, with algorithmic fallback)."""
    claims = [c for c in (claims or []) if c and c.strip()]
    n = max(1, min(20, num_questions))

    nvidia_items = _generate_nvidia(topic, claims, n) if allow_nvidia else None
    items = nvidia_items or _generate_algorithmic(topic, claims, n)
    source = "nvidia_nim" if nvidia_items else "algorithmic"

    quiz = {"topic": topic or "Spotting Misinformation", "count": 0, "source": source, "questions": []}
    for i, item in enumerate(items[:n], 1):
        entry = {"id": i, "question": item["question"], "options": item["options"],
                 "skill": item.get("skill", "media literacy")}
        if include_answers:
            entry["answer_index"] = item["answer_index"]
            entry["explanation"] = item.get("explanation", "")
        quiz["questions"].append(entry)
    quiz["count"] = len(quiz["questions"])
    if include_answers:
        quiz["answer_key"] = {q["id"]: q["answer_index"] for q in quiz["questions"]}
    return quiz


def generate_worksheet(topic: str = "", claims: Optional[List[str]] = None, num_prompts: int = 5) -> Dict:
    """Short-answer worksheet prompts (open questions, no fixed answers)."""
    claims = [c for c in (claims or []) if c and c.strip()]
    prompts: List[str] = []
    for c in claims:
        short = (c[:90] + "…") if len(c) > 90 else c
        prompts.append(f'Investigate the claim "{short}". List two independent sources you checked and your verdict, with reasoning.')
    generic = [
        "Pick a trending news story. Use lateral reading to find two independent sources. Do they agree? Cite them.",
        "Find an image shared as 'breaking news'. Reverse-image-search it. When/where did it really come from?",
        "Identify one emotional or urgent phrase in a post you saw this week. Why is that a manipulation signal?",
        "Find a statistic shared without a source. Trace it to the original study. Was it represented fairly?",
        "Explain, in your own words, the difference between a primary source and a secondary source, with an example.",
    ]
    i = 0
    while len(prompts) < num_prompts and i < len(generic):
        prompts.append(generic[i]); i += 1
    return {"topic": topic or "Media Literacy Worksheet", "prompts": prompts[:num_prompts]}
