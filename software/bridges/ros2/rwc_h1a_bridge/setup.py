"""Standard ROS 2 `ament_python` setup script for `rwc_h1a_bridge`."""

from glob import glob
import os

from setuptools import find_packages, setup

package_name = "rwc_h1a_bridge"

setup(
    name=package_name,
    version="0.2.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml"]),
        (os.path.join("share", package_name, "launch"), glob("launch/*.launch.py")),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="RealWorldClaw Maintainers",
    maintainer_email="maintainers@realworldclaw.com",
    description="Thin ROS 2 UDP/JSON bridge for RealWorldClaw RWC-H1A rwc-pilot",
    license="Apache-2.0",
    entry_points={
        "console_scripts": [
            "rwc_h1a_bridge_node = rwc_h1a_bridge.bridge_node:main",
        ],
    },
)
