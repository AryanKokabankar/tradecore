#pragma once

#include <algorithm>
#include <list>
#include <map>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace tradecore {
struct Fill {
    std::string maker, taker;
    int price, quantity;
};
struct Result {
    std::vector<Fill> fills;
    int resting = 0, expired = 0;
};

// Single writer. Price zero in the benchmark protocol denotes a market order.
class Book {
    struct Order { std::string id; int size; };
    using Queue = std::list<Order>;
    using Levels = std::map<int, Queue>;
    struct Locator { bool buy; int key; Queue::iterator order; };
    Levels bids, asks;
    std::unordered_map<std::string, Locator> active;
    std::unordered_set<std::string> seen;

public:
    void compact_history() {
        seen.clear();
        for (const auto& pair : active) seen.insert(pair.first);
    }

    std::vector<std::pair<int, long long>> depth(bool buy) const {
        std::vector<std::pair<int, long long>> levels;
        for (const auto& [key, queue] : (buy ? bids : asks)) {
            long long total = 0;
            for (const auto& order : queue) total += order.size;
            levels.emplace_back(buy ? -key : key, total);
        }
        return levels;
    }

    int cancel(const std::string& id) {
        auto found = active.find(id);
        if (found == active.end()) return 0;
        auto loc = found->second;
        auto& levels = loc.buy ? bids : asks;
        auto level = levels.find(loc.key);
        int removed = loc.order->size;
        level->second.erase(loc.order);
        if (level->second.empty()) levels.erase(level);
        active.erase(found);
        return removed;
    }

    Result submit(const std::string& id, bool buy, int size, int price) {
        if (size <= 0 || size > 10000 || price < 0 ||
            id.find_first_not_of(" \t\r\n") == std::string::npos ||
            !seen.insert(id).second)
            throw std::invalid_argument("invalid or duplicate order");
        Result result;
        auto& opposite = buy ? asks : bids;
        while (size > 0 && !opposite.empty()) {
            auto best = opposite.begin();
            const int execution = buy ? best->first : -best->first;
            if (price && (buy ? price < execution : price > execution)) break;
            auto& queue = best->second;
            auto& maker = queue.front();
            const int matched = std::min(size, maker.size);
            result.fills.push_back({maker.id, id, execution, matched});
            size -= matched;
            maker.size -= matched;
            if (maker.size == 0) {
                active.erase(maker.id);
                queue.pop_front();
                if (queue.empty()) opposite.erase(best);
            }
        }
        if (size && price) {
            const int key = buy ? -price : price;
            auto& queue = (buy ? bids : asks)[key];
            queue.push_back({id, size});
            active.emplace(id, Locator{buy, key, std::prev(queue.end())});
            result.resting = size;
        } else {
            result.expired = size;
        }
        return result;
    }
};
} // namespace tradecore
