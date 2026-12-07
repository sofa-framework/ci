FROM ubuntu:24.04

SHELL ["/bin/bash", "-c"]

ADD "https://www.sofa-framework.org/rand/" ForceNoCache


RUN userdel -r ubuntu \
    && useradd --no-log-init ci --uid 1000 --home /home/ci --create-home --shell /bin/bash
ENV HOME=/home/ci


# Install APT tools and repos, system tools, build tools, core deps and plugins deps
# (single layer, with apt lists removed, to keep the image small)
RUN apt-get update && apt-get upgrade -y \
    && apt-get install -y \
        apt-utils \
        software-properties-common \
    && add-apt-repository ppa:git-core/ppa \
    && add-apt-repository ppa:deadsnakes/ppa \
    && apt-get update && apt-get upgrade -y \
    && apt-get install -y \
        git \
        gh \
        net-tools \
        vim \
        wget \
        curl \
        ca-certificates \
        zip \
        unzip \
        cmake \
        patchelf \
        build-essential \
        ninja-build=1.11.\* \
        gcc=4:13.\* \
        g++=4:13.\* \
        clang=1:18.0-\* \
        ccache \
        libboost-all-dev=1.83.\* \
        libglew-dev=2.2.\* \
        freeglut3-dev=3.4.\* \
        zlib1g-dev=1:1.3.\* \
        libeigen3-dev=3.4.\* \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y \
        python3.12-dev \
        python3-pip \
        python3.13 \
        python3.13-dev \
        python3.14 \
        python3.14-dev \
        libpng-dev libjpeg-dev libtiff-dev \
        libblas-dev \
        liblapack-dev \
        libsuitesparse-dev \
        libavcodec-dev libavformat-dev libavutil-dev libswscale-dev \
        libassimp-dev \
        libzmq3-dev liboscpack-dev \
        libxrandr-dev libxinerama-dev libxcursor-dev libxi-dev \
        libtinyxml2-dev \
        xorg-dev \
        libgtk-3-dev \
        libsuitesparse-dev \
        libopenblas-dev \
    && apt-get clean -y && rm -rf /var/lib/apt/lists/*

ENV DEBIAN_FRONTEND noninteractive
ENV VM_BUILDS_IMGUI="true"
# Install pip, numpy, scipy, pybind11
ARG PYBIND11_VERSION=3.0.1
RUN for v in 3.12 3.13 3.14; do \
        python$v -m pip install --no-cache-dir numpy scipy matplotlib pybind11==$PYBIND11_VERSION mypy pybind11-stubgen rpyc prettytable ct3 --break-system-packages || exit 1; \
    done \
    && rm -rf /root/.cache
ENV VM_HAS_ASSIMP="true"
ENV VM_HAS_OPENCASCADE="true"


# Install CMake
ARG CMAKE_VERSION=3.28.3
RUN curl -fsSL -o /tmp/cmake.sh https://github.com/Kitware/CMake/releases/download/v$CMAKE_VERSION/cmake-$CMAKE_VERSION-Linux-x86_64.sh \
    && chmod a+x /tmp/cmake.sh \
    && /tmp/cmake.sh --skip-license --prefix=/usr/local \
    && rm -f /tmp/cmake.sh

###################################
#
# Install CUDA
# Same as cuda-toolkit-12-9 minus the metapackage's cuda-tools (Nsight, profilers, debuggers...),
# cuda-documentation and cuda-nvml-dev. nvcc and ALL runtime/-dev libraries are kept
# (cudart, cublas, cusparse, cusolver, cufft, curand, npp, nvrtc, ... as needed by plugins / cuDSS).
RUN wget -O /tmp/cuda-keyring_1.1-1_all.deb https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2404/x86_64/cuda-keyring_1.1-1_all.deb \
    && dpkg -i /tmp/cuda-keyring_1.1-1_all.deb \
    && rm -f /tmp/cuda-keyring_1.1-1_all.deb \
    && apt-get update \
    && apt-get -y install \
        cuda-compiler-12-9 \
        cuda-libraries-dev-12-9 \
        cuda-toolkit-12-9-config-common \
    && apt-get clean -y && rm -rf /var/lib/apt/lists/*
ENV VM_HAS_CUDA="true"
ENV PATH=$PATH:/usr/local/cuda/bin


###################################

# Disable core dumps
RUN printf '\n# Disable core dumps\n* soft core 0\n* hard core 0\n' >> /etc/security/limits.conf

# Init /builds directory
WORKDIR /builds

# Set env vars
ENV PYTHONIOENCODING="UTF-8"
ENV PYTHONUSERBASE="/tmp/pythonuserbase"
RUN mkdir -p "$PYTHONUSERBASE" && chmod -R 777 "$PYTHONUSERBASE"
ENV VM_PYTHON3_EXECUTABLE="/usr/bin/python3.12"
ENV VM_PYBIND11_CONFIG_EXECUTABLE="/usr/bin/python3.12 -m pybind11"
RUN git config --system user.name 'SOFA Bot' || git config --global user.name 'SOFA Bot'
RUN git config --system user.email '<>' || git config --global user.email '<>'

# TMP: fix Boost+CMake issue with a symlink
RUN ln -s /usr/include /include || true

# Cleanup
RUN apt-get clean -y \
    && apt-get autoremove -y \
    && rm -rf /tmp/*

# In-process env settings
COPY docker-entrypoint.sh /
RUN chmod a+x /docker-entrypoint.sh
ENTRYPOINT ["/docker-entrypoint.sh"]

# Define default command.
CMD ["/bin/bash"]
