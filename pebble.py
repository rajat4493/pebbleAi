#!/usr/bin/env python3
"""
Pebble: minimal local agentic AI (stdlib-only, v0.1)
Commands:
  - models             : list Ollama models
  - create <name>      : scaffold a simple agent file
  - run <agent.py>     : run an agent in a chat REPL (local via Ollama)

Agent .py format (example):
  MODEL = "llama3"
  SYSTEM_PROMPT = "You are a helpful local assistant."

No cloud. No external deps. Requires Ollama installed locally.
"""
#Importing all the libraries needed for the code to run
import argparse #To parse the command line arguments/comments
import json #To be used to write in the memory file in json format
import subprocess #To run system commands like Ollama run
import sys #System related functions and operations
import textwrap #Foramtting the text in a better way
from pathlib import Path #To handle file system paths
import importlib.util #To import modules, in this case agent file as function

# ----------------- Setup -----------------#Every code needs a folder to store its data
APP_DIR = Path.cwd() # A folder in the present working directory
STATE_DIR = APP_DIR / ".pebble" #A hidden folder in the present working directory
STATE_DIR.mkdir(exist_ok=True) #Create the folder if it doesn't exist, this is impodentic as it will give error if the folder already exists

# ----------------- Ollama helpers -----------------
#Here we first check if ollama is installed or not, if not we give a message to the user to install it

def check_ollama_installed():
    """Check if Ollama is installed and accessible"""
    try:
        subprocess.run(["ollama", "--version"], 
                      capture_output=True, check=True, timeout=5)
        return True
    except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return False

def list_models():
    # Check Ollama first, give specific error
    if not check_ollama_installed():
        print("❌ Ollama not found. Install from https://ollama.com/ and try again.")
        return []
    
    try:
        out = subprocess.check_output(["ollama", "list"], text=True)
    except subprocess.CalledProcessError as e:
        print("❌ Ollama installed but failed to list models:", e)
        return []
    
    # Parse model list
    lines = [l for l in out.splitlines() if l.strip()]
    if lines and "MODEL" in lines[0].upper():
        lines = lines[1:]
    
    if not lines:
        print("No models found. Install one with: ollama pull llama3")
        return []
        
    return [l.split()[0] for l in lines]

def ollama_generate(model: str, prompt: str) -> str:
    # Remove Ollama check here - assume it was verified earlier
    # OR keep it for safety if this can be called independently
    try:
        proc = subprocess.run(
            ["ollama", "run", model],
            input=prompt,
            text=True,
            capture_output=True,
            check=True,
        )
        return proc.stdout.strip()
    except FileNotFoundError:
        return "❌ Ollama not found. Install from https://ollama.com/."
    except subprocess.CalledProcessError as e:
        return f"❌ Ollama error:\n{e.stdout or ''}\n{e.stderr or ''}".strip()
# ----------------- Agent loading -----------------
#First we check if there is specific agent file created by user or not, if not we use default settings like Model Llama3 and system prompt as "You are a helpful assistant"
def load_agent_module(agent_path: Path):
    if not agent_path.exists():
        print(f"❌ Agent file not found: {agent_path}")
        sys.exit(1)
    spec = importlib.util.spec_from_file_location("agent_mod", str(agent_path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore
    # Defaults if missing
    model = getattr(mod, "MODEL", "llama3")
    sys_prompt = getattr(mod, "SYSTEM_PROMPT", "You are a helpful assistant.")
    return model, sys_prompt

# ----------------- Memory (v0.1 simple JSON) -----------------
# Simple JSON file which acts as memory for that agent so that it can remember previous conversations
def memory_path(agent_file: Path) -> Path:
    return STATE_DIR / (agent_file.stem + ".memory.json") #Using stem to get the name of agent file so that we can create memory file with same name

#Since LLM work on token and they have some limit, any call range between 50-200 token so to be on safer side we keep max_items as 12
def load_memory(agent_file: Path, max_items: int = 12): 
    mp = memory_path(agent_file)
    if not mp.exists():
        return []
    try:
        data = json.loads(mp.read_text(encoding="utf-8"))
        return data[-max_items:]
    except Exception:
        return []

def save_memory(agent_file: Path, messages):
    mp = memory_path(agent_file)
    mp.write_text(json.dumps(messages, ensure_ascii=False, indent=2), encoding="utf-8")

# ----------------- Commands -----------------
def cmd_models(_args):
    models = list_models()  # This handles all error messages now
    if models:  # Only print if we actually got models
        print("Installed models:")
        for m in models:
            print("  -", m)
# ----------------- Create agent -----------------
#This function creates a new agent file with default settings like Model Llama3 and system prompt
#The user can change the agent based on their requirements

def cmd_create(args):
    name = args.name
    if not name.endswith(".py"):
        name = name + ".py"
    path = APP_DIR / name
    if path.exists():
        print(f"❌ File already exists: {path}")
        sys.exit(1)
    template = textwrap.dedent(
        '''\
        # Pebble agent template (stdlib-only)
        # Change MODEL to any local Ollama model you have (e.g., "llama3", "qwen2:7b")
        MODEL = "llama3"
        SYSTEM_PROMPT = "You are a friendly local assistant. Keep answers concise."

        # You can add TOOL functions later; for now we keep it minimal.
        '''
    )
    path.write_text(template, encoding="utf-8")
    print(f"✅ Created agent: {path}")

#Every LLM needs a context before responding to user input, here we create a simple context with system prompt, brief memory and latest user input
#This takes last 12 interactions from memory to keep it within token limit

def render_context(system_prompt: str, memory, user_input: str) -> str:
    """
    Simple context composer for v0.1: system + brief memory + latest user input.
    Later we'll switch to a proper chat JSON format for Ollama.
    """
    past = "\n".join([f"User: {m['user']}\nAssistant: {m['assistant']}" for m in memory])
    return f"""\
[System]
{system_prompt}

[Conversation so far]
{past}

[User]
{user_input}

[Instruction]
Reply helpfully and concisely.
"""
#This is the heart of the code where we run the agent in a REPL loop
#We first load the agent file and its memory, then we take user input and generate response
#We keep doing this until user types :q or bye or exit
def cmd_run(args):
    agent_file = Path(args.agent)
    model, sys_prompt = load_agent_module(agent_file)
    mem = load_memory(agent_file)

    print(f"🪨 Pebble — running `{agent_file.name}` with model `{model}`")
    print("Type `:q`or bye or exit to quit.\n")

    while True:
        try:
            user = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n👋 Bye")
            break
        if user == ":q" or user == "bye " or user == "exit":
            print("👋 Bye")
            break
        prompt = render_context(sys_prompt, mem, user)
        ans = ollama_generate(model, prompt)
        print("\nAssistant:", ans, "\n")
        mem.append({"user": user, "assistant": ans})
        mem = mem[-12:]  # prune
        save_memory(agent_file, mem)

# ----------------- CLI -----------------

def main():
    parser = argparse.ArgumentParser(prog="pebble", description="Pebble: local agentic AI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_models = sub.add_parser("models", help="List installed Ollama models")
    p_models.set_defaults(func=cmd_models)

    p_create = sub.add_parser("create", help="Create a new agent file")
    p_create.add_argument("name", help="Agent name (with or without .py)")
    p_create.set_defaults(func=cmd_create)

    p_run = sub.add_parser("run", help="Run an agent")
    p_run.add_argument("agent", help="Path to agent file (e.g., chatbot.py)")
    p_run.set_defaults(func=cmd_run)

    args = parser.parse_args()
    args.func(args)

if __name__ == "__main__":
    main()
