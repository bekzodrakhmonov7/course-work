# The network log of the model-policy suite (evaluation/harness/policy.py): tcpdump, built here from a pinned Alpine
# rather than taken from a third-party capture image. Run beside a container in its network namespace:
#   docker run --rm --network container:<name> --cap-add NET_RAW --cap-add NET_ADMIN -v <folder>:/out wiki-eval-tcpdump \
#       -i any -U -w /out/<name>.pcap
FROM alpine:3.22@sha256:49340b346798875b5592e5d420241f2f9cfba5f47e62ebb1446a1b34734e898f
RUN apk add --no-cache tcpdump=4.99.5-r1
ENTRYPOINT ["tcpdump"]
