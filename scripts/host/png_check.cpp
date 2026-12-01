// Runs the firmware's PNG decoder on the Mac: png_check page.png > page.bin
// writes the 192,000 panel bytes; errors go to stderr with exit status 1.
// Built by scripts/test_png_page.py against host/miniz.h.
#include <stdio.h>
#include <string.h>

#include <vector>

#include "png_page.h"

static std::vector<uint8_t> gFile;

static bool readFile(uint32_t offset, void *dst, size_t len) {
  if (offset > gFile.size() || len > gFile.size() - offset) return false;
  memcpy(dst, gFile.data() + offset, len);
  return true;
}

static void writeOut(const uint8_t *data, size_t len) { fwrite(data, 1, len, stdout); }

int main(int argc, char **argv) {
  if (argc != 2) {
    fprintf(stderr, "usage: %s page.png\n", argv[0]);
    return 2;
  }
  FILE *f = fopen(argv[1], "rb");
  if (!f) {
    perror(argv[1]);
    return 2;
  }
  uint8_t buf[4096];
  for (size_t n; (n = fread(buf, 1, sizeof(buf), f)) > 0;) gFile.insert(gFile.end(), buf, buf + n);
  fclose(f);
  // Verify first, as the firmware does before touching the panel.
  const char *error = pngDecode(readFile, gFile.size(), nullptr);
  if (!error) error = pngDecode(readFile, gFile.size(), writeOut);
  if (error) {
    fprintf(stderr, "%s\n", error);
    return 1;
  }
  return 0;
}
