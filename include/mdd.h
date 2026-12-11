/* duel-engine as a library: the same JSON-lines protocol as the duel-engine program (README.md), in-process.
   AGPL-3.0-or-later: a program that links this library is a work based on it and must offer its own complete source
   to everyone it gives the program to.

     mdd_engine* e = mdd_open();
     mdd_send(e, "{\"cmd\":\"init\",\"cdb\":\"cards.cdb\",\"scripts\":\"CardScripts.zip\"}");
     for(const char* line; (line = mdd_poll(e)); ) { ... one output line: a JSON object, no newline ... }
     mdd_close(e);

   mdd_send runs one command to the end (a duel up to its next prompt) before it returns and queues every line the
   program would print for it, in order; mdd_poll hands them out. The program (src/driver.cpp) is exactly that loop over
   stdin / stdout, so both give the same lines for the same commands.
   Each engine has its own card data, scripts and duel: nothing is shared between engines, so every mdd_open starts
   from scratch. One engine may be used from one thread at a time; different engines may run on different threads.
   Nothing here throws or exits: a command that fails answers {"ev":"error","error":...} and the engine stays usable. */
#ifndef MDD_H
#define MDD_H

#ifdef __cplusplus
extern "C" {
#endif

typedef struct mdd_engine mdd_engine;

/* A new engine with no card data yet (send "init" first). NULL only when out of memory. */
mdd_engine* mdd_open(void);

/* Runs one command: one JSON line, UTF-8, without the newline. Empty lines are ignored. Returns 1 once the engine got
   {"cmd":"quit"} (it then ignores every later command), else 0. */
int mdd_send(mdd_engine* e, const char* line);

/* The next output line, or NULL when there is none. The text stays valid until the next call on this engine. */
const char* mdd_poll(mdd_engine* e);

/* Ends the engine: frees its duel, card data and scripts. NULL is fine. */
void mdd_close(mdd_engine* e);

/* The engine's version, as "ready" reports it (e.g. "0.5.0"). */
const char* mdd_version(void);

#ifdef __cplusplus
}
#endif

#endif /* MDD_H */
