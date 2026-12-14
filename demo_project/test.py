
from ollama import chat

response = chat(
    model="qwen3.5:4b",
    messages=[
        {
            "role": "system",
            "content": "You are a Socratic teaching assistant. "
                       "Guide students with concise questions."
        },
        {
            "role": "user",
            "content": "What is a primary key?"
        }
    ],
    think=True,
    stream=True,
    options={
        "num_predict": 1200,
        "temperature": 1,
        "top_p": 0.95,
        "top_k": 20,
        "repeat_penalty": 1.0,
        "presence_penalty": 1.5,
        }
)

last = None
for chunk in response:
    if chunk.message.thinking:
        print(chunk.message.thinking, end="", flush=True)

    if chunk.message.content:
        print(chunk.message.content, end="", flush=True)
    last = chunk


print(f"\nTotal time: {last.total_duration / 1e9:.2f}s")
print(f"Model loading: {last.load_duration / 1e9:.2f}s")
print(f"Generation: {last.eval_duration / 1e9:.2f}s")
print(f"Generated tokens: {last.eval_count}")

