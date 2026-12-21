// Runs the firmware's basic page on the Mac: basic_check YYYYMMDD > page.bin
// writes the 192,000 panel bytes; errors go to stderr with exit status 1.
// Built by scripts/test_basic_page.py.
#include <stdio.h>
#include <stdlib.h>

#include "basic_page.h"

static void writeOut(const uint8_t *data, size_t len) { fwrite(data, 1, len, stdout); }

int main(int argc, char **argv) {
  if (argc != 2) {
    fprintf(stderr, "usage: %s YYYYMMDD\n", argv[0]);
    return 2;
  }
  const char *error = basicDecode(strtoul(argv[1], nullptr, 10), writeOut);
  if (error) {
    fprintf(stderr, "%s\n", error);
    return 1;
  }
  return 0;
}
