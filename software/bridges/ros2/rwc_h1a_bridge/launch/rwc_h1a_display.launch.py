"""Turnkey ROS 2 display launch file for RealWorldClaw RWC-H1A.

Loads `hardware/humanoid-a/description/rwc_h1a.urdf` into `robot_state_publisher`,
starts `rwc_h1a_bridge_node` bridged to `rwc-pilot --headless --sim --bridge-udp 127.0.0.1:9450`,
and optionally launches `rviz2` when `use_rviz:=true`.

Design stage / host simulation only — zero physical RWC-H1A hardware has been printed or energized.
"""

from __future__ import annotations

import os
from pathlib import Path


def resolve_default_urdf_path() -> Path:
    """Locate `hardware/humanoid-a/description/rwc_h1a.urdf` relative to repo or env override."""
    env_urdf = os.environ.get("RWC_H1A_URDF_PATH")
    if env_urdf:
        return Path(env_urdf)
    here = Path(__file__).resolve()
    rel = Path("hardware/humanoid-a/description/rwc_h1a.urdf")
    for parent in here.parents:
        candidate = parent / rel
        if candidate.is_file():
            return candidate
    return rel


def generate_launch_description():  # type: ignore[no-untyped-def]
    from launch import LaunchDescription  # type: ignore[import-not-found]
    from launch.actions import DeclareLaunchArgument  # type: ignore[import-not-found]
    from launch.conditions import IfCondition  # type: ignore[import-not-found]
    from launch.substitutions import (  # type: ignore[import-not-found]
        Command,
        LaunchConfiguration,
    )
    from launch_ros.actions import Node  # type: ignore[import-not-found]
    from launch_ros.parameter_descriptions import ParameterValue  # type: ignore[import-not-found]

    default_urdf = str(resolve_default_urdf_path())
    urdf_path = LaunchConfiguration("urdf_path")
    bridge_addr = LaunchConfiguration("bridge_addr")
    rate_hz = LaunchConfiguration("rate_hz")
    use_rviz = LaunchConfiguration("use_rviz")

    robot_description = ParameterValue(
        Command(["cat ", urdf_path]),
        value_type=str,
    )

    return LaunchDescription(
        [
            DeclareLaunchArgument(
                "urdf_path",
                default_value=default_urdf,
                description="Path to RealWorldClaw RWC-H1A URDF file",
            ),
            DeclareLaunchArgument(
                "bridge_addr",
                default_value="127.0.0.1:9450",
                description="HOST:PORT where `rwc-pilot --bridge-udp` is listening",
            ),
            DeclareLaunchArgument(
                "rate_hz",
                default_value="50.0",
                description="ROS 2 bridge polling and publish rate in Hz",
            ),
            DeclareLaunchArgument(
                "use_rviz",
                default_value="false",
                description="Set true to launch rviz2 alongside robot_state_publisher",
            ),
            Node(
                package="robot_state_publisher",
                executable="robot_state_publisher",
                name="robot_state_publisher",
                output="screen",
                parameters=[{"robot_description": robot_description}],
            ),
            Node(
                package="rwc_h1a_bridge",
                executable="rwc_h1a_bridge_node",
                name="rwc_h1a_bridge_node",
                output="screen",
                parameters=[
                    {
                        "bridge_addr": bridge_addr,
                        "rate_hz": rate_hz,
                    }
                ],
            ),
            Node(
                package="rviz2",
                executable="rviz2",
                name="rviz2",
                output="screen",
                condition=IfCondition(use_rviz),
            ),
        ]
    )
