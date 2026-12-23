/* Create directories in a fresh, unmounted, memory-only NTFS volume.
 * Used by build_a14_stock_usb.py in Linux / WSL. No device path argument.
 */
#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>
#include <ntfs-3g/volume.h>
#include <ntfs-3g/dir.h>
#include <ntfs-3g/unistr.h>

static void fail(const char *message)
{
    fprintf(stderr, "NTFS staging failed (%s, errno %d)\n", message, errno);
    exit(1);
}

static long long number(const char *s)
{
    char *end;
    errno = 0;
    long long n = strtoll(s, &end, 10);
    if (errno || !*s || *end)
        fail("number");
    return n;
}

int main(int argc, char **argv)
{
    if (argc != 6)
        fail("arguments");
    long long fd = number(argv[1]), size = number(argv[5]);
    if (fd < 3 || fd > INT32_MAX || size != -1)
        fail("range");
    char path[64], label[128] = {0};
    snprintf(path, sizeof(path), "/proc/self/fd/%lld", fd);
    struct stat st;
    int seals = fcntl(fd, F_GET_SEALS);
    if (fstat(fd, &st) || !S_ISREG(st.st_mode) || st.st_nlink != 0 ||
            st.st_size != ((16LL << 30) - (1 << 20)) || seals < 0 ||
            !(seals & F_SEAL_GROW) || !(seals & F_SEAL_SHRINK) ||
            readlink(path, label, sizeof(label)-1) < 0 ||
            strcmp(label, "/memfd:gr86-stock-ntfs (deleted)") != 0)
        fail("private memory volume");
    if (strcmp(argv[2], "add") || argv[3][0] != '/' ||
            strstr(argv[3], "..") || !argv[4][0] || strlen(argv[4]) > 120 ||
            strpbrk(argv[4], "/\\:") || !strcmp(argv[4], ".") || !strcmp(argv[4], ".."))
        fail("member name");
    ntfs_set_locale();
    ntfs_volume *vol = ntfs_mount(path, NTFS_MNT_NONE);
    if (!vol)
        fail("open volume");
    ntfs_inode *parent = ntfs_pathname_to_inode(vol, NULL, argv[3]);
    if (!parent)
        fail("parent");
    ntfschar *name = NULL;
    int len = ntfs_mbstoucs(argv[4], &name);
    if (len <= 0 || len > 120)
        fail("name conversion");
    ntfs_inode *file = ntfs_create(parent, 0, name, len, S_IFDIR);
    free(name);
    if (!file)
        fail("create");
    if (ntfs_inode_close(file))
        fail("close file");
    if (ntfs_inode_close(parent))
        fail("close parent");
    if (ntfs_umount(vol, FALSE))
        fail("unmount");
    return 0;
}
