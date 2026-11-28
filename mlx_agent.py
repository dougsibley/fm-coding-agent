import json
import inspect
import os
import re
from mlx_lm import load, generate
from typing import List, Dict, Any, Tuple
from pathlib import Path

MODEL_ID = "mlx-community/Qwen3-8B-4bit"
ENABLE_THINKING = True
MAX_TOKENS = 8000
_model, _tokenizer = load(MODEL_ID)

SYSTEM_PROMPT = """
You are a helpful coding assistant whose goal is to help complete coding tasks. 
You have access to a series of tools you can execute. Here are the tools you have access to:

{tool_list_str}

When you want to use a tool reply with exactly one line in the format: 'tool: TOOL_NAME({{JSON_ARGS}})' and nothing else.
JSON_ARGS must be a JSON object using the parameter names, for example:
tool: list_files({{"path": "."}})
tool: read_file({{"filename": "helloworld.py"}})
Use compact single-line JSON with double quotes. After receiving a tool_result(...) message, continue the task.
If a tool_result contains "error", read it and fix your call; do not give up.
"""

YOU_COLOR = "\u001b[94m"
ASSISTANT_COLOR = "\u001b[93m"
RESET_COLOR = "\u001b[0m"

ROOT = Path.cwd().resolve()

MAX_FILE_CHARS = 24000      # keep file contents small for the on-device context window
MAX_RESULT_CHARS = 30000   # cap on any tool result sent back to the model
MAX_STEPS = 15              # max model calls per user message

def resolve_abs_path(path_str: str) -> Path:
    path = Path(path_str).expanduser().resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError(f"Path outside project: {path}")
    return path
def read_file_tool(filename: str) -> Dict[str, Any]:
    """
    Gets the full content of a file provided by the user.
    :param filename: The name of the file to read.
    :return: The full content of the file.
    """
    full_path = resolve_abs_path(filename)
    if not full_path.is_file():
        return {"file_path": str(full_path), "error": "File not found. Use list_files to see what exists."}
    content = full_path.read_text(encoding="utf-8", errors="replace")
    truncated = len(content) > MAX_FILE_CHARS
    return {
        "file_path": str(full_path),
        "content": content[:MAX_FILE_CHARS],
        "truncated": truncated
    }

def list_files_tool(path: str) -> Dict[str, Any]:
    """
    Lists the files in a directory provided by the user.
    :param path: The path to the directory to list files from.
    :return: A list of files in the directory.
    """
    full_path = resolve_abs_path(path)
    if not full_path.is_dir():
        return {"path": str(full_path), "error": "Not a directory."}
    all_files = []
    for item in full_path.iterdir():
        all_files.append({
            "filename": item.name,
            "type": "file" if item.is_file() else "dir"
        })
    return {
        "path": str(full_path),
        "files": all_files
    }

def edit_file_tool(path: str, old_str: str, new_str: str) -> Dict[str, Any]:
    """
    Replaces first occurrence of old_str with new_str in file. If old_str is empty, creates/overwrites file with new_str.
    :param path: The path to the file to edit.
    :param old_str: The string to replace.
    :param new_str: The string to replace with.
    :return: A dictionary with the path to the file and the action taken.
    """
    full_path = resolve_abs_path(path)
    p = Path(full_path)
    if old_str == "":
        p.write_text(new_str, encoding="utf-8")
        return {
            "path": str(full_path),
            "action": "created_file"
        }
    if not p.is_file():
        return {
            "path": str(full_path),
            "error": "File not found. To create it, call edit_file with old_str set to \"\"."
        }
    original = p.read_text(encoding="utf-8")
    count = original.count(old_str)
    if count == 0:
        return {
            "path": str(full_path),
            "error": "old_str not found in file. Call read_file and copy the exact text."
        }
    if count > 1:
        return {
            "path": str(full_path),
            "error": f"old_str matches {count} places. Include more surrounding text."
        }
    edited = original.replace(old_str, new_str, 1)
    p.write_text(edited, encoding="utf-8")
    return {
        "path": str(full_path),
        "action": "edited"
    }

TOOL_REGISTRY = {
    "read_file": read_file_tool,
    "list_files": list_files_tool,
    "edit_file": edit_file_tool
}

def get_tool_str_representation(tool_name: str) -> str:
    tool = TOOL_REGISTRY[tool_name]
    return f"""
    Name: {tool_name}
    Description: {tool.__doc__}
    Signature: {inspect.signature(tool)}
    """

def create_full_system_prompt() -> str:
    tool_str_repr = ""
    for tool_name in TOOL_REGISTRY:
        tool_str_repr += "TOOL\n===" + get_tool_str_representation(tool_name)
        tool_str_repr += f"\n{"="*15}\n"
    return SYSTEM_PROMPT.format(tool_list_str=tool_str_repr)

def extract_tool_invocations(text: str) -> List[Tuple[str, Dict[str, Any]]]:
    """Return list of (tool_name, args) requested in 'tool: name({...})' lines.

    The parser expects single-line, compact JSON in parentheses.
    """
    invocations: List[Tuple[str, Dict[str, Any]]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line.startswith("tool:"):
            continue
        # Expected format: tool: NAME(JSON)
        try:
            after = line[len("tool:") :].strip()
            name, rest = after.split("(", 1)
            name = name.strip()
            args, _ = json.JSONDecoder().raw_decode(rest)
            invocations.append((name, args))
        except Exception as e:
            print(f"\u001b[91m  ✗ could not parse tool call: {line} ({type(e).__name__}: {e})\u001b[0m")
            continue
    return invocations

def execute_llm_call(conversation: list[dict[str, str]]) -> str:
    # chat templates know "system", not OpenAI's "developer"
    messages = [
        {"role": "system" if m["role"] == "developer" else m["role"], "content": m["content"]}
        for m in conversation
    ]
    prompt = _tokenizer.apply_chat_template(
        messages,
        add_generation_prompt=True,
        enable_thinking=ENABLE_THINKING,
    )
    out = generate(
        _model,
        _tokenizer,
        prompt=prompt,
        max_tokens=MAX_TOKENS,
        verbose=False,
    )
    thinking = re.search(r"<think>(.*?)</think>", out, flags=re.DOTALL)
    if thinking:
        print(f"\u001b[90m[thinking] {thinking.group(1).strip()}\u001b[0m") 
    # strip <think>...</think> so reasoning is never parsed as tool calls or stored in history
    return re.sub(r"<think>.*?</think>", "", out, flags=re.DOTALL).strip()

def run_tool(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """Run a tool and always return a dict; errors go back to the model instead of crashing."""
    tool = TOOL_REGISTRY.get(name)
    if tool is None:
        return {"error": f"Unknown tool '{name}'. Available: {', '.join(TOOL_REGISTRY)}"}
    try:
        if name == "read_file":
            return tool(args.get("filename", "."))
        if name == "list_files":
            return tool(args.get("path", "."))
        if name == "edit_file":
            return tool(args.get("path", "."), args.get("old_str", ""), args.get("new_str", ""))
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}
    return {"error": f"No dispatcher for tool '{name}'"}

def run_coding_agent_loop():
    conversation = [{
        "role": "developer",
        "content": create_full_system_prompt()
    }] 
    while True:
        try:
            user_msg = input(f"{YOU_COLOR}You{RESET_COLOR}: ")
        except (EOFError, KeyboardInterrupt):
            break
        conversation.append({
            "role": "user",
            "content": user_msg.strip()
        })
        seen_calls = set()
        for step in range(MAX_STEPS):
            try:
                assistant_resp = execute_llm_call(conversation)
            except Exception as e:
                print(f"{ASSISTANT_COLOR}Assistant{RESET_COLOR}: [model error: {e}]")
                break
            print(f"{ASSISTANT_COLOR}Assistant{RESET_COLOR}: {assistant_resp}")
            conversation.append({
                "role": "assistant",
                "content": assistant_resp
            })
            tool_invocations = extract_tool_invocations(assistant_resp)
            if not tool_invocations:
                break
            for name, args in tool_invocations[:1]:          # only take the first tool call per turn
                key = (name, json.dumps(args, sort_keys=True))
                if name == "edit_file" and key in seen_calls:  # only block repeated edits, not reads
                    resp = {"error": "You already made this exact edit and it failed. Read the file and copy the exact text for old_str."}
                else:
                    seen_calls.add(key)
                    resp = run_tool(name, args)
                    if name == "edit_file" and "error" not in resp:
                        seen_calls.clear()                     # file changed, so earlier calls may be valid again
                result_text = json.dumps(resp, ensure_ascii=False)[:MAX_RESULT_CHARS]
                if isinstance(resp, dict) and "error" in resp:
                    print(f"\u001b[91m  ✗ {name} error: {resp['error']}\u001b[0m")      # red
                else:
                    print(f"\u001b[90m  ↳ {result_text[:300]}\u001b[0m") 
                conversation.append({
                    "role": "user",
                    "content": f"tool_result({result_text})"
                })
        else:
            print(f"{ASSISTANT_COLOR}Assistant{RESET_COLOR}: [stopped after {MAX_STEPS} steps]")
            


if __name__ == "__main__":
    run_coding_agent_loop()
