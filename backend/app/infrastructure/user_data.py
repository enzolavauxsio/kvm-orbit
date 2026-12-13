"""Normalize built-in cloud seeds across Alpine, Debian and Ubuntu."""
import yaml


def normalize_user_data(value):
    data = yaml.safe_load(value)
    if not isinstance(data, dict):
        raise ValueError("Invalid cloud user-data.")
    alpine = any(isinstance(user, dict) and user.get("shell") == "/bin/sh" for user in data.get("users", []))
    for user in data.get("users", []):
        if not isinstance(user, dict):
            continue
        groups = user.get("groups", [])
        if isinstance(groups, str):
            groups = [x.strip() for x in groups.split(",") if x.strip()]
        invalid = "sudo" if alpine else "wheel"
        user["groups"] = [group for group in groups if group != invalid]
    keyboard = data.pop("keyboard", {})
    french = keyboard.get("layout") == "fr"
    # Preserve the corrected seed when it is edited a second time.
    french = french or "setupcon --save" in data.get("runcmd", []) or any(
        isinstance(cmd, str) and "setup-keymap fr" in cmd for cmd in data.get("runcmd", []))
    commands = data.setdefault("runcmd", [])
    if french and alpine:
        command = "setup-keymap fr fr-azerty || true"
        if command not in commands:
            commands.insert(0, command)
    elif french:
        packages = data.setdefault("packages", [])
        if "console-setup" not in packages:
            packages.append("console-setup")
        data["package_update"] = True
        data.setdefault("debconf_selections", {})["keyboard"] = (
            "keyboard-configuration keyboard-configuration/layoutcode string fr\n"
            "keyboard-configuration keyboard-configuration/modelcode string pc105\n"
        )
        if "setupcon --save" not in commands:
            commands.insert(0, "setupcon --save")
    return "#cloud-config\n" + yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
