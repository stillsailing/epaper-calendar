#include "provision.h"

#include <Arduino.h>
#include <DNSServer.h>
#include <Preferences.h>
#include <WebServer.h>
#include <WiFi.h>
#include <time.h>

namespace {

constexpr uint32_t kConnectTimeoutMs = 15000;
constexpr uint32_t kLingerMs = 3000;  // After success, let the phone's poll see it.
constexpr int kMaxNetworks = 20;
constexpr uint8_t kDnsPort = 53;

enum class Attempt { Idle, Connecting, Ok, Failed };

String htmlEscape(const String &text) {
  String out;
  out.reserve(text.length());
  for (char c : text) {
    if (c == '&') out += "&amp;";
    else if (c == '<') out += "&lt;";
    else if (c == '>') out += "&gt;";
    else if (c == '"') out += "&quot;";
    else out += c;
  }
  return out;
}

const char kHead[] =
    "<!doctype html><html lang=\"zh\"><head><meta charset=\"utf-8\">"
    "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
    "<title>日历配网</title><style>"
    "body{font:17px/1.5 -apple-system,sans-serif;margin:0 auto;max-width:420px;padding:24px 16px;"
    "color:#222;background:#fafaf7}h1{font-size:24px;margin:0 0 4px}p{color:#555;margin:0 0 20px}"
    "label{display:block;margin:16px 0 6px;font-weight:600}"
    "select,input{width:100%;box-sizing:border-box;font-size:17px;padding:10px;border:1px solid #bbb;"
    "border-radius:8px;background:#fff}button{margin-top:24px;width:100%;padding:12px;font-size:18px;"
    "border:0;border-radius:8px;background:#c33;color:#fff}a{color:#c33}"
    "</style></head><body>";

String formPage(const String &networks, const String &error) {
  String page = kHead;
  page += "<h1>日历配网</h1><p>选择家里的 Wi-Fi 并填写密码。只支持 2.4 GHz 网络。</p>";
  if (error.length()) page += "<p style=\"color:#c33\">" + htmlEscape(error) + "</p>";
  page += "<form method=\"post\" action=\"/save\"><label>Wi-Fi</label><select name=\"ssid\">";
  page += networks;
  page += "<option value=\"\">其他（在下面输入名称）</option></select>"
          "<input name=\"manual\" placeholder=\"隐藏网络的名称\" style=\"margin-top:8px\">"
          "<label>密码</label><input name=\"pass\" type=\"password\" autocomplete=\"off\">"
          "<button>连接并保存</button></form></body></html>";
  return page;
}

String waitPage(const String &ssid) {
  String page = kHead;
  page += "<h1>正在连接</h1><p id=\"s\">正在连接 " + htmlEscape(ssid) +
          "，最多 15 秒……</p>"
          "<p>如果这个页面断开了，请看日历屏幕：显示“配网成功”就是成功了；"
          "还是配网页，就重新连上日历的热点再试一次。</p>"
          "<script>const s=document.getElementById('s');function poll(){fetch('/status')"
          ".then(r=>r.text()).then(t=>{if(t=='ok')s.textContent='连接成功，已保存。"
          "日历屏幕稍后会显示“配网成功”，现在可以关掉这个页面。';else if(t.startsWith('fail:'))"
          "s.innerHTML=t.slice(5)+' <a href=\"/\">重新填写</a>';else setTimeout(poll,1000)})"
          ".catch(()=>setTimeout(poll,1500))}poll()</script></body></html>";
  return page;
}

// <option> list of nearby networks, strongest first, without duplicates.
String scanNetworks() {
  const int found = WiFi.scanNetworks();
  Serial.printf("[wifi] %d networks found\n", found < 0 ? 0 : found);
  String options;
  String seen = "\n";
  for (int i = 0, listed = 0; i < found && listed < kMaxNetworks; i++) {
    const String ssid = WiFi.SSID(i);
    if (!ssid.length() || seen.indexOf("\n" + ssid + "\n") >= 0) continue;
    seen += ssid + "\n";
    listed++;
    const String name = htmlEscape(ssid);
    options += "<option value=\"" + name + "\">" + name +
               (WiFi.encryptionType(i) == WIFI_AUTH_OPEN ? "（无密码）" : "") + "</option>";
  }
  WiFi.scanDelete();
  return options;
}

void saveNetwork(const String &ssid, const String &password) {
  Preferences prefs;
  prefs.begin("wifi", false);
  prefs.putString("ssid", ssid);
  prefs.putString("pass", password);
  prefs.end();
}

}  // namespace

PortalResult runWifiPortal(const char *apSsid, const char *apPassword, uint32_t timeoutMs,
                           bool (*cancelled)(), void (*idle)()) {
  WiFi.persistent(false);  // Credentials go to our own NVS namespace, only once tested.
  WiFi.setAutoReconnect(false);
  WiFi.mode(WIFI_STA);
  const String networks = scanNetworks();  // Before the hotspot starts, so it is not disturbed.

  WiFi.mode(WIFI_AP_STA);
  if (!WiFi.softAP(apSsid, apPassword)) {
    Serial.println("[wifi] Hotspot could not start");
    return PortalResult::Failed;
  }
  const IPAddress ip = WiFi.softAPIP();
  DNSServer dns;
  dns.start(kDnsPort, "*", ip);  // Every name resolves here: the phone shows the setup page.
  WebServer server(80);
  Serial.printf("[wifi] Hotspot %s up; setup page at http://%s/\n", apSsid, ip.toString().c_str());

  Attempt attempt = Attempt::Idle;
  String ssid, password, failure;
  uint32_t attemptAt = 0;
  const String home = "http://" + ip.toString() + "/";

  server.on("/", HTTP_GET, [&] {
    server.send(200, "text/html; charset=utf-8", formPage(networks, failure));
  });
  server.on("/save", HTTP_POST, [&] {
    String chosen = server.arg("manual");
    chosen.trim();
    if (!chosen.length()) chosen = server.arg("ssid");
    if (!chosen.length() || chosen.length() > 32) {
      failure = "请选择或输入 Wi-Fi 名称。";
      server.sendHeader("Location", home, true);
      server.send(302, "text/plain", "");
      return;
    }
    if (attempt != Attempt::Connecting && attempt != Attempt::Ok) {
      ssid = chosen;
      password = server.arg("pass");
      failure = "";
      attempt = Attempt::Connecting;
      attemptAt = millis();
      Serial.printf("[wifi] Trying %s\n", ssid.c_str());
      WiFi.begin(ssid.c_str(), password.c_str());
    }
    server.send(200, "text/html; charset=utf-8", waitPage(ssid));
  });
  server.on("/status", HTTP_GET, [&] {
    const char *state = attempt == Attempt::Ok ? "ok" : attempt == Attempt::Connecting ? "connecting" : "idle";
    server.send(200, "text/plain; charset=utf-8",
                attempt == Attempt::Failed ? "fail:" + htmlEscape(failure) : String(state));
  });
  // Captive-portal checks (Apple's hotspot-detect.html, Android's generate_204,
  // ...) and anything else get sent to the setup page.
  server.onNotFound([&] {
    server.sendHeader("Location", home, true);
    server.send(302, "text/plain", "");
  });
  server.begin();

  const uint32_t start = millis();
  PortalResult result = PortalResult::TimedOut;
  for (;;) {
    dns.processNextRequest();
    server.handleClient();
    if (idle) idle();
    if (attempt == Attempt::Connecting) {
      const wl_status_t status = WiFi.status();
      if (status == WL_CONNECTED) {
        saveNetwork(ssid, password);
        Serial.printf("[wifi] Connected to %s; saved\n", ssid.c_str());
        attempt = Attempt::Ok;
        attemptAt = millis();
      } else if (status == WL_NO_SSID_AVAIL || status == WL_CONNECT_FAILED ||
                 millis() - attemptAt > kConnectTimeoutMs) {
        failure = status == WL_NO_SSID_AVAIL
                      ? "找不到 " + ssid + "。请确认名称，或者把日历拿近路由器。"
                      : "连不上 " + ssid + "，密码可能不对。";
        Serial.printf("[wifi] Connecting to %s failed (status %d)\n", ssid.c_str(), status);
        WiFi.disconnect();
        attempt = Attempt::Failed;
      }
    } else if (attempt == Attempt::Ok) {
      if (millis() - attemptAt > kLingerMs) {
        result = PortalResult::Saved;
        break;
      }
    } else if (cancelled && cancelled()) {
      Serial.println("[wifi] Setup cancelled");
      result = PortalResult::Cancelled;
      break;
    } else if (millis() - start > timeoutMs) {
      Serial.println("[wifi] Setup timed out");
      break;
    }
    delay(5);
  }
  server.stop();
  dns.stop();
  WiFi.softAPdisconnect(true);
  if (result == PortalResult::Saved) WiFi.mode(WIFI_STA);
  return result;
}

bool wifiJoinSaved(uint32_t timeoutMs, void (*idle)()) {
  Preferences prefs;
  if (!prefs.begin("wifi", true)) return false;  // Never set up.
  const String ssid = prefs.getString("ssid"), password = prefs.getString("pass");
  prefs.end();
  if (!ssid.length()) return false;
  WiFi.persistent(false);
  WiFi.setAutoReconnect(false);
  WiFi.mode(WIFI_STA);
  WiFi.begin(ssid.c_str(), password.c_str());
  const uint32_t start = millis();
  while (WiFi.status() != WL_CONNECTED) {
    if (millis() - start > timeoutMs) {
      Serial.printf("[wifi] Could not join %s (status %d)\n", ssid.c_str(), WiFi.status());
      return false;
    }
    if (idle) idle();
    delay(50);
  }
  Serial.printf("[wifi] Joined %s in %lu ms (RSSI %d dBm)\n", ssid.c_str(),
                static_cast<unsigned long>(millis() - start), WiFi.RSSI());
  return true;
}

bool networkTime(LocalTime &time, uint32_t timeoutMs) {
  if (WiFi.status() != WL_CONNECTED) return false;
  configTime(8 * 3600, 0, "ntp.aliyun.com", "pool.ntp.org");
  struct tm now;
  if (!getLocalTime(&now, timeoutMs)) {
    Serial.println("[wifi] No answer from the time servers");
    return false;
  }
  time = {static_cast<uint16_t>(now.tm_year + 1900), static_cast<uint8_t>(now.tm_mon + 1),
          static_cast<uint8_t>(now.tm_mday), static_cast<uint8_t>(now.tm_hour),
          static_cast<uint8_t>(now.tm_min), static_cast<uint8_t>(now.tm_sec)};
  return true;
}

void wifiOff() {
  if (WiFi.getMode() == WIFI_OFF) return;  // Never started: leave the driver alone.
  WiFi.disconnect(true);
  WiFi.mode(WIFI_OFF);
}
