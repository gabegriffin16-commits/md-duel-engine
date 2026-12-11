// duel-engine, the program: reads commands (JSON lines) from stdin, runs each in the engine library (include/mdd.h)
// and prints the lines it answers to stdout. AGPL-3.0-or-later. See README.md for the protocol.
#include <cstdio>
#include <iostream>
#include <string>
#include "mdd.h"

int main(int argc, char** argv) {
	if(argc > 1 && std::string(argv[1]) == "--version") { std::printf("duel-engine %s\n", mdd_version()); return 0; }
	std::ios::sync_with_stdio(false);
	mdd_engine* e = mdd_open();
	if(!e) return 1;
	std::string line;
	while(std::getline(std::cin, line)) {
		int quit = mdd_send(e, line.c_str());
		while(const char* out = mdd_poll(e)) std::cout << out << "\n";
		std::cout.flush();
		if(quit) break;
	}
	mdd_close(e);
	return 0;
}
