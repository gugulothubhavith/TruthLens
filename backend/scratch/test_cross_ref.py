from openai import OpenAI
import os
from dotenv import load_dotenv

load_dotenv()

api_key = os.getenv("NVIDIA_API_KEY", "")
client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=api_key
)

system_prompt = (
    "You are an expert fact-checking stance detector. Your job is to determine whether a given text snippet "
    "SUPPORTS, CONTRADICTS, or is IRRELEVANT to a claim.\n"
    "You must output ONLY a valid JSON object with the following keys:\n"
    "  - 'stance': 'SUPPORTS', 'CONTRADICTS', or 'IRRELEVANT'\n"
    "  - 'confidence': a float between 0.0 and 1.0 representing your confidence in this classification\n"
    "  - 'reason': a short, one-sentence explanation of why the text supports, contradicts, or is irrelevant to the claim.\n"
    "  - 'best_quote': the exact phrase or sentence from the text snippet that best demonstrates this stance (or empty string if irrelevant).\n"
    "Return ONLY the raw JSON object. Do not wrap it in markdown code blocks."
)

claim = "Drinking petrol cures all diseases."
snippet = "Drinking petrol or gasoline is extremely dangerous. It is highly toxic to human organs and can result in severe illness or death."

completion = client.chat.completions.create(
    model="meta/llama-3.3-70b-instruct",
    messages=[
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Claim: '{claim}'\nText snippet from source:\n\"\"\"\n{snippet}\n\"\"\""}
    ],
    temperature=0.1,
    max_tokens=400
)

print("RESPONSE:")
print(completion.choices[0].message.content)
