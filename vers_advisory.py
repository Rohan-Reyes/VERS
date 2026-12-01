"""Retrieve handbook sections and draft an advisory for operator review."""

import json
import os
import re
from urllib.request import Request, urlopen

TERMS = {
    1: r"fire|flame|smoke",
    2: r"flood|water",
    3: r"life form|intruder|occupancy",
    4: r"gas|mq-2",
    5: r"wind|weather|storm|typhoon",
}


def retrieve(handbook, hazards, is_faulty):
    incident = " ".join(hazards).lower()
    references = []
    for match in re.finditer(r"^(\d+)\. ([^\n]+)\n(.*?)(?=^\d+\. |\Z)", handbook, re.M | re.S):
        number, heading, section = match.groups()
        if re.search(TERMS[int(number)], incident):
            references.append((f"VERS Handbook §{number} · {heading}", section.strip()))
    if "earthquake" in incident:
        references.append(("Earthquake guidance (duck, cover, hold)",
                           "While shaking: duck, cover and hold. When it stops: leave calmly, go to open ground, "
                           "expect aftershocks and stay out of damaged buildings. "
                           "Near the coast after strong shaking, move to higher ground."))
    if is_faulty:
        references.append(("VERS · Sensor verification",
                           "Ask the operator to verify the reading independently and follow the site's maintenance procedure."))
    return references


def draft_advisory(handbook, hazards, risk_score, is_faulty, gemini_client=None):
    references = retrieve(handbook, hazards, is_faulty)
    titles = [title for title, _ in references]
    if not references:
        return "No matching protocol was retrieved. Review the incident and consult your site procedure.", "System", titles

    context = "\n\n".join(f"{title}\n{content}" for title, content in references)
    prompt = (
        "Draft a brief advisory for review by an emergency operations officer. "
        "Use only the reference excerpts below and distinguish sensor faults from confirmed hazards. "
        "Do not assert that the incident is confirmed. Do not direct anyone to operate equipment, "
        "enter danger, or perform repairs. Use plain text with at most three sentences.\n\n"
        f"Hazard categories: {', '.join(hazards)}. Risk score: {risk_score}/100. "
        f"Diagnostic fault: {is_faulty}.\n\nReferences:\n{context}"
    )
    account = os.getenv("VERS_CF_ACCOUNT_ID")
    credentials = os.getenv("CREDENTIALS_DIRECTORY")
    token = os.getenv("VERS_CF_AI_TOKEN")
    if not token and credentials:
        try:
            with open(os.path.join(credentials, "workers-ai"), encoding="utf-8") as secret:
                token = secret.read().strip()
        except FileNotFoundError:
            pass
    if account and token:
        try:
            request = Request(
                f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1/chat/completions",
                data=json.dumps({
                    "model": os.getenv("VERS_CF_AI_MODEL", "@cf/meta/llama-3.1-8b-instruct-fast"),
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": 180,
                    "temperature": 0.2,
                }).encode(),
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            )
            with urlopen(request, timeout=12) as response:
                answer = json.load(response)["choices"][0]["message"]["content"].strip()
            if answer:
                return answer, "Cloudflare Workers AI", titles
        except (OSError, ValueError, KeyError, IndexError, AttributeError, TypeError) as error:
            print(f"[AI] Workers AI unavailable ({type(error).__name__}); using fallback.")
    if gemini_client is not None:
        try:
            answer = gemini_client.models.generate_content(model="gemini-2.5-flash", contents=prompt).text.strip()
            if answer:
                return answer, "Gemini", titles
        except Exception as error:
            print(f"[AI] Gemini unavailable ({type(error).__name__}); using fallback.")
    return "Review the referenced protocols and verify the sensor observations before dispatch.", "Handbook lookup", titles
