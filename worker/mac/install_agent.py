"""launchd agent for the render worker, wrapped in caffeinate so the Mac does not idle-sleep mid-render.

CLI: python install_agent.py            print the plist (changes nothing)
     python install_agent.py install    write it to ~/Library/LaunchAgents and start it
     python install_agent.py uninstall  stop it and remove it
"""
import os, plistlib, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LABEL = "net.solcredio.fphouse.render"
PLIST = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"
LOG = Path.home() / "Library/Logs/fphouse-render.log"


def plist():
    python = HERE.parents[1] / ".venv/bin/python"
    return {"Label": LABEL,
            "ProgramArguments": ["/usr/bin/caffeinate", "-i", "-s", str(python), str(HERE / "render_worker.py")],
            "WorkingDirectory": str(HERE), "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 60,
            "EnvironmentVariables": {"PATH": f"{Path.home()}/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"},  # claude, ffmpeg
            "StandardOutPath": str(LOG), "StandardErrorPath": str(LOG)}


if __name__ == "__main__":
    action, domain = (sys.argv[1:] or ["print"])[0], f"gui/{os.getuid()}"
    if action == "print":
        sys.stdout.buffer.write(plistlib.dumps(plist()))
    elif action == "install":
        if not (HERE / ".env").is_file():
            sys.exit(f"ERROR: create {HERE / '.env'} first (see .env.example)")
        PLIST.parent.mkdir(parents=True, exist_ok=True)
        PLIST.write_bytes(plistlib.dumps(plist()))
        subprocess.run(["launchctl", "bootout", f"{domain}/{LABEL}"], capture_output=True)  # replace a running copy
        subprocess.run(["launchctl", "bootstrap", domain, str(PLIST)], check=True)
        print(f"installed; log: {LOG}")
    elif action == "uninstall":
        subprocess.run(["launchctl", "bootout", f"{domain}/{LABEL}"], capture_output=True)
        PLIST.unlink(missing_ok=True)
        print("uninstalled")
    else:
        sys.exit(__doc__)
