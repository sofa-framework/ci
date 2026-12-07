# Stage 1: download and unpack the binaries (the zips never reach the final image)
FROM ubuntu:22.04 AS fetch

ARG BINARIES_BRANCH=master
ARG BINARIES_CONFIG=standard
RUN apt-get update && apt-get install -y unzip \
    && rm -rf /var/lib/apt/lists/*
ADD https://ci.inria.fr/sofa-ci-dev/job/nightly-generate-binaries/CI_BRANCH=${BINARIES_BRANCH},CI_SCOPE=${BINARIES_CONFIG}/lastSuccessfulBuild/artifact/Linux/*zip*/Linux.zip \
    /tmp/sofa/
RUN mkdir -p /tmp/sofa/zip /sofa_root \
    && unzip /tmp/sofa/Linux.zip -d /tmp/sofa/zip \
    && unzip /tmp/sofa/zip/Linux/SOFA_*.zip -d /tmp/sofa/binaries \
    && mv /tmp/sofa/binaries/SOFA_*/* /sofa_root \
    && chmod +x /sofa_root/bin/runSofa*


# Stage 2: final image
FROM ubuntu:22.04

SHELL ["/bin/bash", "-c"]

RUN useradd --no-log-init sofa --uid 1000 --home /home/sofa --create-home --shell /bin/bash
ENV HOME="/home/sofa"

# Install tools and runtime dependencies
RUN apt-get update && apt-get upgrade -y \
    && apt-get install -y \
        zip \
        unzip \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y libopengl0 libqt5webenginecore5 \
    && apt-get clean -y && rm -rf /var/lib/apt/lists/*

# Install SOFA binaries
ARG BINARIES_BRANCH=master
ARG BINARIES_CONFIG=standard
ENV SOFA_ROOT=/opt/sofa
COPY --from=fetch --chown=sofa:sofa /sofa_root $SOFA_ROOT
RUN ln -sf $SOFA_ROOT/bin/runSofa /bin/runSofa

# Init WORKDIR
WORKDIR "$SOFA_ROOT"

# In-process env settings
COPY docker-entrypoint.sh /
RUN chmod a+x /docker-entrypoint.sh
ENTRYPOINT ["/docker-entrypoint.sh"]

# Define default command.
CMD ["/bin/bash"]
