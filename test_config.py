from desktop_agent import DesktopAgent
from desktop_agent.components.shell import ShellButton, ShellSwitch, ShellTextSensor, ShellNumber

with DesktopAgent(broker_host="localhost", device_name="Silver") as agent:
    ShellButton(
        namespace="silver", identifier="media_player_play", name="Media Player Play",
        icon="mdi:play", command="system-control media play"
    )

    ShellSwitch(
        namespace="silver", identifier="audio_muted", name="Audio Muted",
        icon="mdi:volume-off", poll_interval=1.0,
        command_on="system-control audio volume mute",
        command_off="system-control audio volume unmute",
        command_state="system-control audio volume muted | grep -q 'yes' && echo true || echo false"
    )
