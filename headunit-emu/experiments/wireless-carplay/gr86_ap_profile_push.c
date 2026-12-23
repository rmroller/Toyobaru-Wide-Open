/* Push a G86W profile-update notification to a running gr86_ap_answerer.
 * Run on the head unit after (re)staging the AP profile file: the file's
 * mtime is the generation, so a regenerated profile invalidates the answerer's
 * stale answers (the answerer re-reads the file itself; nothing but the
 * generation traverses the socket).
 *
 * Usage: gr86_ap_profile_push <profile.json> [port]
 * Exit 0 when the answerer applied the update, 1 on stale/invalid/error.
 */
#include <arpa/inet.h>
#include <netinet/in.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <unistd.h>

#define DEFAULT_PORT 7083
#define FRAME_LEN 16

static int transfer(int fd, uint8_t *bytes, size_t length, int sending) {
    size_t done = 0;
    while (done < length) {
        ssize_t count = sending ? send(fd, bytes + done, length - done, MSG_NOSIGNAL)
                                : recv(fd, bytes + done, length - done, 0);
        if (count <= 0)
            return -1;
        done += (size_t)count;
    }
    return 0;
}

int main(int argc, char **argv) {
    if (argc < 2 || argc > 3) {
        fprintf(stderr, "usage: %s <profile.json> [port]\n", argv[0]);
        return 2;
    }
    uint16_t port = argc == 3 ? (uint16_t)strtoul(argv[2], NULL, 0) : DEFAULT_PORT;
    struct stat info;
    if (stat(argv[1], &info)) {
        fprintf(stderr, "push: cannot stat %s\n", argv[1]);
        return 1;
    }
    uint64_t generation = (uint64_t)info.st_mtime;

    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0)
        return 1;
    struct sockaddr_in address = {.sin_family = AF_INET, .sin_port = htons(port)};
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (connect(fd, (struct sockaddr *)&address, sizeof address)) {
        fprintf(stderr, "push: answerer not listening on 127.0.0.1:%u\n", port);
        return 1;
    }
    uint8_t frame[FRAME_LEN] = {0}, ack[FRAME_LEN] = {0};
    memcpy(frame, "G86W", 4);
    frame[4] = 1;
    frame[5] = 2;
    memcpy(frame + 8, &generation, 8);
    int status = 3;
    if (transfer(fd, frame, sizeof frame, 1) == 0 &&
        transfer(fd, ack, sizeof ack, 0) == 0 &&
        !memcmp(ack, "G86W", 4) && ack[4] == 1 && ack[5] == 3)
        status = ack[6];
    close(fd);
    static const char *const names[] = {"applied", "stale", "invalid-profile", "error"};
    fprintf(stderr, "push: generation=%llu %s\n", (unsigned long long)generation,
            names[status > 3 ? 3 : status]);
    return status == 0 ? 0 : 1;
}
