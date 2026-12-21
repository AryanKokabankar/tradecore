#include "book.hpp"
#include <chrono>
#include <fstream>
#include <iostream>

using namespace tradecore;
using Clock = std::chrono::steady_clock;
struct Command { char op; std::string id; int quantity, price; };

int main(int argc, char** argv) {
    if (argc != 4) return 1;
    std::ifstream input(argv[1]);
    std::ofstream trace(argv[2]);
    std::vector<Command> commands;
    Command c;
    while (input >> c.op >> c.id >> c.quantity >> c.price) commands.push_back(c);
    if (!input.eof() || commands.empty() || !trace) return 2;
    const int repeats = std::stoi(argv[3]);
    for (int pass = 0; pass <= repeats; ++pass) {
        Book book;
        std::vector<long long> times;
        times.reserve(commands.size());
        size_t fills = 0;
        auto start = Clock::now();
        for (const auto& cmd : commands) {
            auto before = Clock::now();
            if (cmd.op == 'C') {
                auto qty = book.cancel(cmd.id);
                if (!pass) trace << "C " << qty << '\n';
            } else {
                auto r = book.submit(cmd.id, cmd.op == 'B', cmd.quantity, cmd.price);
                fills += r.fills.size();
                if (!pass) {
                    trace << "R " << r.resting << ' ' << r.expired << '\n';
                    for (const auto& f : r.fills)
                        trace << "F " << f.maker << ' ' << f.taker << ' ' << f.price << ' ' << f.quantity << '\n';
                }
            }
            times.push_back(std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-before).count());
        }
        double elapsed = std::chrono::duration<double>(Clock::now() - start).count();
        if (!pass) {
            // Check each residual quantity on the untimed verification pass.
            for (const auto& cmd : commands)
                if (cmd.op != 'C') trace << "L " << book.cancel(cmd.id) << '\n';
            trace.close();
            continue;
        }
        std::sort(times.begin(), times.end());
        std::cout << static_cast<long long>(commands.size()/elapsed) << ' ' << fills;
        for (int percentile : {50, 95, 99})
            std::cout << ' ' << times[(percentile*times.size()-1)/100];
        std::cout << '\n';
    }
}
