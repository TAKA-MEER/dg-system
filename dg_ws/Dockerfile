FROM ros:humble-ros-base

ENV DEBIAN_FRONTEND=noninteractive
ENV ROS_DOMAIN_ID=10
# ホストの作業ツリー（マウントした dg_ws）に root 所有の __pycache__ を残さない
ENV PYTHONDONTWRITEBYTECODE=1

RUN apt-get update && apt-get install -y \
    python3-pip \
    python3-colcon-common-extensions \
    python3-pytest \
    python3-aiohttp \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /root/dg_ws
SHELL ["/bin/bash", "-c"]
CMD ["bash", "scripts/run.sh"]
