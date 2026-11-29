"""
Coding agent using Claude's native tool calling.

Usage:
  python3 claude_agent.py                          # interactive
  python3 claude_agent.py --prompt-file PROMPT.md  # one Ralph-loop iteration
Env:
  ANTHROPIC_API_KEY   required (put it in .env)
  CLAUDE_MODEL        optional, default claude-sonnet-5-5
"""
import inspect
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict

from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv()
_client = Anthropic()  # reads ANTHROPIC_API_KEY
MODEL_ID = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")

MAX_TOKENS = 8000          # max output per reply (whole-file writes need room)
MAX_FILE_CHARS = 60000     # truncate file reads beyond this
MAX_RESULT_CHARS = 70000   # cap on any tool result sent back
MAX_STEPS = 25             # max model calls per user message

YOU_COLOR = "\u001b[94m"
ASSISTANT_COLOR = "\u001b[93m"
GREY = "\u001b[90m"
RED = "\u001b[91m"
RESET_COLOR = "\u001b[0m"

ROOT = Path.cwd().resolve()

SYSTEM_PROMPT = f"""You are a helpful coding assistant working in the project folder {ROOT}.
Use the provided tools to inspect, change and run code.
- Read a file before editing it.
- For small files, or when changing most of a file, use write_file with the complete new content.
  Use edit_file only for small, targeted changes, copying old_str exactly from read_file output.
- After changing code, run it or its tests with run_command and fix any errors you see.
- Don't hide errors with bare `except Exception`; catch specific exceptions.
- If a tool returns an error, read it and adjust your approach. Don't repeat a failing call unchanged.
When the task is done, reply with a short summary of what you changed."""


# ---------------------------------------------------------------- tools

def resolve_abs_path(path_str: str) -> Path:
    path = Path(path_str).expanduser()
    if not path.is_absolute():
        path = ROOT / path
    path = path.resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError(f"Path outside project: {path}")
    return path


def read_file_tool(filename: str) -> Dict[str, Any]:
    """
    Gets the full content of a file in the project.
    :param filename: Path to the file, relative to the project folder.
    """
    full_path = resolve_abs_path(filename)
    if not full_path.is_file():
        return {"file_path": str(full_path), "error": "File not found. Use list_files to see what exists."}
    content = full_path.read_text(encoding="utf-8", errors="replace")
    return {
        "file_path": str(full_path),
        "content": content[:MAX_FILE_CHARS],
        "truncated": len(content) > MAX_FILE_CHARS,
    }


def list_files_tool(path: str) -> Dict[str, Any]:
    """
    Lists the files and folders in a directory of the project.
    :param path: Directory to list, relative to the project folder. Use "." for the project root.
    """
    full_path = resolve_abs_path(path)
    if not full_path.is_dir():
        return {"path": str(full_path), "error": "Not a directory."}
    files = [{"filename": p.name, "type": "file" if p.is_file() else "dir"}
             for p in sorted(full_path.iterdir())]
    return {"path": str(full_path), "files": files}


def edit_file_tool(path: str, old_str: str, new_str: str) -> Dict[str, Any]:
    """
    Replaces one exact occurrence of old_str with new_str in an existing file.
    old_str must match the file exactly (including whitespace) and appear exactly once.
    :param path: Path to the file, relative to the project folder.
    :param old_str: The exact text to replace.
    :param new_str: The replacement text.
    """
    p = resolve_abs_path(path)
    if not p.is_file():
        return {"path": str(p), "error": "File not found. Use write_file to create it."}
    original = p.read_text(encoding="utf-8")
    count = original.count(old_str) if old_str else 0
    if count == 0:
        return {"path": str(p), "error": "old_str not found in file. Read the file and copy the exact text, or use write_file."}
    if count > 1:
        return {"path": str(p), "error": f"old_str matches {count} places. Include more surrounding text."}
    p.write_text(original.replace(old_str, new_str, 1), encoding="utf-8")
    return {"path": str(p), "action": "edited"}


def write_file_tool(path: str, content: str) -> Dict[str, Any]:
    """
    Creates a file or completely overwrites it with new content.
    :param path: Path to the file, relative to the project folder.
    :param content: The full new content of the file.
    """
    p = resolve_abs_path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return {"path": str(p), "action": "wrote_file", "chars": len(content)}


ALLOWED_COMMANDS = {"python3", "pytest"}

def run_command_tool(command: str) -> Dict[str, Any]:
    """
    Runs a command in the project folder and returns its output. Only python3 and pytest are allowed.
    Programs cannot read keyboard input (stdin is empty), so test logic through functions.
    :param command: The command to run, e.g. "pytest -q" or "python3 hello_world.py".
    """
    args = shlex.split(command)
    if not args or args[0] not in ALLOWED_COMMANDS:
        return {"error": f"Only these commands are allowed: {', '.join(sorted(ALLOWED_COMMANDS))}"}
    try:
        r = subprocess.run(args, cwd=ROOT, capture_output=True, text=True,
                           timeout=60, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return {"error": "Command timed out after 60s."}
    return {"exit_code": r.returncode, "stdout": r.stdout[-4000:], "stderr": r.stderr[-4000:]}


TOOL_REGISTRY = {
    "read_file": read_file_tool,
    "list_files": list_files_tool,
    "edit_file": edit_file_tool,
    "write_file": write_file_tool,
    "run_command": run_command_tool,
}


def build_tool_schema(name: str, func) -> Dict[str, Any]:
    """Turn a Python function's docstring and signature into a Claude tool definition."""
    description_lines, param_descriptions = [], {}
    for line in (inspect.getdoc(func) or "").splitlines():
        m = re.match(r":param (\w+):\s*(.*)", line.strip())
        if m:
            param_descriptions[m.group(1)] = m.group(2)
        else:
            description_lines.append(line.strip())
    params = list(inspect.signature(func).parameters)
    return {
        "name": name,
        "description": " ".join(l for l in description_lines if l),
        "input_schema": {
            "type": "object",
            "properties": {p: {"type": "string", "description": param_descriptions.get(p, "")} for p in params},
            "required": params,
        },
    }


TOOLS = [build_tool_schema(name, func) for name, func in TOOL_REGISTRY.items()]


def run_tool(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """Run a tool and always return a dict; errors go back to the model instead of crashing."""
    tool = TOOL_REGISTRY.get(name)
    if tool is None:
        return {"error": f"Unknown tool '{name}'."}
    try:
        return tool(**args)
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}


# ---------------------------------------------------------------- agent loop

def call_claude(messages: list) -> Any:
    """Stream one reply, printing text as it arrives. Returns the final Message."""
    print(f"{ASSISTANT_COLOR}Assistant{RESET_COLOR}: ", end="", flush=True)
    with _client.messages.stream(
        model=MODEL_ID,
        max_tokens=MAX_TOKENS,
        system=SYSTEM_PROMPT,
        tools=TOOLS,
        messages=messages,
    ) as stream:
        for text in stream.text_stream:
            print(text, end="", flush=True)
        final = stream.get_final_message()
    print()
    return final


def add_user_text(messages: list, text: str) -> None:
    """Append user text, merging into a trailing user turn (roles must alternate)."""
    if messages and messages[-1]["role"] == "user":
        content = messages[-1]["content"]
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        content.append({"type": "text", "text": text})
        messages[-1]["content"] = content
    else:
        messages.append({"role": "user", "content": text})


def run_task(messages: list, user_msg: str) -> list:
    add_user_text(messages, user_msg)
    seen_edits = set()

    for step in range(MAX_STEPS):
        try:
            response = call_claude(messages)
        except KeyboardInterrupt:
            print(f"\n{RED}[interrupted]{RESET_COLOR}")
            return messages
        except Exception as e:
            print(f"{RED}[model error] {type(e).__name__}: {e}{RESET_COLOR}")
            return messages

        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason == "max_tokens":
            print(f"{RED}[reply hit MAX_TOKENS={MAX_TOKENS}; it may be cut off]{RESET_COLOR}")
        if response.stop_reason != "tool_use":
            return messages  # Claude is done (or stopped); back to the user

        # Every tool_use block must get a matching tool_result in the next user message
        tool_results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            print(f"{GREY}  → {block.name}({json.dumps(block.input, ensure_ascii=False)[:200]}){RESET_COLOR}")

            key = (block.name, json.dumps(block.input, sort_keys=True))
            if block.name == "edit_file" and key in seen_edits:
                result = {"error": "You already made this exact edit. Read the file again or use write_file."}
            else:
                result = run_tool(block.name, block.input)
                if block.name == "edit_file":
                    seen_edits.add(key)

            is_error = isinstance(result, dict) and "error" in result
            result_text = json.dumps(result, ensure_ascii=False)[:MAX_RESULT_CHARS]
            if is_error:
                print(f"{RED}  ✗ {result['error']}{RESET_COLOR}")
            else:
                print(f"{GREY}  ↳ {result_text[:300]}{RESET_COLOR}")

            tool_results.append({
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": result_text,
                "is_error": is_error,
            })

        messages.append({"role": "user", "content": tool_results})

    print(f"{RED}[stopped after {MAX_STEPS} steps]{RESET_COLOR}")
    return messages


def run_coding_agent_loop():
    messages: list = []
    while True:
        try:
            user_msg = input(f"{YOU_COLOR}You{RESET_COLOR}: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if user_msg:
            messages = run_task(messages, user_msg)


def run_once(prompt_file: str):
    """One Ralph iteration: fresh context, one task, then exit."""
    run_task([], Path(prompt_file).read_text(encoding="utf-8"))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--prompt-file":
        run_once(sys.argv[2])
    else:
        run_coding_agent_loop()
