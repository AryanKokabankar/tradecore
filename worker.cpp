#include "book.hpp"
#include <cstdlib>
#include <iostream>
#include <sstream>
#include <memory>
#include <cstdint>
#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
using Socket = SOCKET;
using Length = int;
constexpr Socket bad = INVALID_SOCKET;
#else
#include <arpa/inet.h>
#include <sys/socket.h>
#include <unistd.h>
#include <csignal>
using Socket = int;
using Length = socklen_t;
constexpr Socket bad = -1;
#define closesocket close
#endif

namespace {
using tradecore::Book;
using tradecore::Result;

void send_all(Socket peer, const std::string& msg) {
    size_t offset = 0;
    while (offset < msg.size()) {
        int sent = send(peer, msg.data()+offset, int(msg.size()-offset), 0);
        if (sent <= 0) throw std::runtime_error("disconnected");
        offset += sent;
    }
}

std::string read_line(Socket peer, std::string& buf) {
    char chunk[8192];
    for (;;) {
        auto pos = buf.find('\n');
        if (pos != std::string::npos) {
            auto line = buf.substr(0, pos);
            buf.erase(0, pos+1);
            return line;
        }
        if (buf.size() > 262144) throw std::runtime_error("frame too large");
        int n = recv(peer, chunk, sizeof chunk, 0);
        if (n <= 0) throw std::runtime_error("disconnected");
        buf.append(chunk, n);
    }
}

void depths(std::ostream& out, const Book& book, bool buy) {
    out << '[';
    bool first = true;
    for (auto [price, size] : book.depth(buy)) {
        if (!first) out << ',';
        first = false;
        out << '[' << price << ',' << size << ']';
    }
    out << ']';
}

// A connection owns exactly one book. A broken stream discards all speculative state.
// Only internal exchange-generated IDs can be serialized into a reply.
void session(Socket peer, const std::string& symbol, const std::string& token) {
    Book book;
    std::string buf;
    if (read_line(peer, buf) != "TC3 " + symbol + " " + token) return;
    send_all(peer, "READY " + symbol + "\n");
    std::uint64_t expected = 1;
    for (;;) {
        std::istringstream in(read_line(peer, buf));
        std::uint64_t seq;
        int n;
        if (!(in >> seq >> n) || seq != expected++ || n < 1 || n > 4096) return;
        std::ostringstream out;
        out << "{\"seq\":" << seq << ",\"results\":[";
        for (int i = 0; i < n; ++i) {
            if (i) out << ',';
            std::string id;
            char op;
            if (!(in >> op)) return;
            if (op == 'H') {
                book.compact_history();
                out << 0;
                continue;
            }
            if (!(in >> id) || id.size() > 64 ||
                id.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.") != std::string::npos) return;
            if (op == 'C') {
                out << book.cancel(id);
                continue;
            }
            int size, price;
            if ((op != 'B' && op != 'S') || !(in >> size >> price)) return;
            Result r = book.submit(id, op == 'B', size, price);
            out << '[' << r.resting << ',' << r.expired << ",[";
            bool comma = false;
            for (const auto& f : r.fills) {
                if (comma) out << ',';
                comma = true;
                out << "[\"" << f.maker << "\",\"" << f.taker << "\"," << f.price << ',' << f.quantity << ']';
            }
            out << "]]";
        }
        std::string extra;
        if (in >> extra) return;
        out << "],\"buy\":";
        depths(out, book, true);
        out << ",\"sell\":";
        depths(out, book, false);
        out << "}\n";
        send_all(peer, out.str());
    }
}
}

int main(int argc, char** argv) {
    if (argc != 3 || !std::getenv("TRADECORE_TOKEN")) return 2;
    const std::string token = std::getenv("TRADECORE_TOKEN");
    const std::string symbol = argv[1];
    const bool local = std::string(argv[2]) == "local";
    if (token.size() < 24 || (!local && std::string(argv[2]) != "service")) return 2;
#ifdef _WIN32
    WSADATA startup;
    if (WSAStartup(MAKEWORD(2,2), &startup)) return 3;
#else
    std::signal(SIGPIPE, SIG_IGN);
#endif
    Socket listener = socket(AF_INET, SOCK_STREAM, 0);
    if (listener == bad) return 4;
    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_port = htons(local ? 0 : 9130);
    addr.sin_addr.s_addr = htonl(local ? INADDR_LOOPBACK : INADDR_ANY);
    if (bind(listener, reinterpret_cast<sockaddr*>(&addr), sizeof addr) || listen(listener, 4)) return 5;
    Length len = sizeof addr;
    if (getsockname(listener, reinterpret_cast<sockaddr*>(&addr), &len)) return 6;
    std::cout << ntohs(addr.sin_port) << std::endl;
    do {
        Socket peer = accept(listener, nullptr, nullptr);
        if (peer == bad) return 7;
        try { session(peer, symbol, token); }
        catch (const std::exception& err) {
            std::cerr << symbol << ": " << err.what() << std::endl;
        }
        closesocket(peer);
    } while (!local);
    closesocket(listener);
#ifdef _WIN32
    WSACleanup();
#endif
    return 0;
}
