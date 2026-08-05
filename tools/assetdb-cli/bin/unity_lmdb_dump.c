/*
 * Dump one sub-database from a Unity single-file LMDB environment.
 *
 * Usage:
 *   unity_lmdb_dump <env-file> <subdb-name>
 *
 * Output:
 *   K <hex-key>
 *   V <hex-value>
 */

#include <stdio.h>
#include <stdlib.h>
#include "lmdb.h"

static void hex_print(FILE* fp, const unsigned char* buf, size_t n)
{
    static const char* hexd = "0123456789abcdef";
    for (size_t i = 0; i < n; ++i) {
        fputc(hexd[buf[i] >> 4], fp);
        fputc(hexd[buf[i] & 0x0f], fp);
    }
}

static int die(const char* what, int rc)
{
    fprintf(stderr, "%s: %s (%d)\n", what, mdb_strerror(rc), rc);
    return 2;
}

int main(int argc, char** argv)
{
    if (argc != 3) {
        fprintf(stderr, "Usage: %s <env-file> <subdb-name>\n", argv[0]);
        return 1;
    }

    MDB_env* env = NULL;
    int rc = mdb_env_create(&env);
    if (rc) return die("mdb_env_create", rc);

    rc = mdb_env_set_maxdbs(env, 64);
    if (rc) {
        mdb_env_close(env);
        return die("mdb_env_set_maxdbs", rc);
    }

    rc = mdb_env_open(env, argv[1], MDB_NOSUBDIR | MDB_RDONLY | MDB_NOLOCK, 0);
    if (rc) {
        mdb_env_close(env);
        return die("mdb_env_open", rc);
    }

    MDB_txn* txn = NULL;
    rc = mdb_txn_begin(env, NULL, MDB_RDONLY, &txn);
    if (rc) {
        mdb_env_close(env);
        return die("mdb_txn_begin", rc);
    }

    MDB_dbi dbi;
    rc = mdb_dbi_open(txn, argv[2], 0, &dbi);
    if (rc) {
        mdb_txn_abort(txn);
        mdb_env_close(env);
        return die("mdb_dbi_open", rc);
    }

    MDB_cursor* cursor = NULL;
    rc = mdb_cursor_open(txn, dbi, &cursor);
    if (rc) {
        mdb_txn_abort(txn);
        mdb_env_close(env);
        return die("mdb_cursor_open", rc);
    }

    MDB_val key, val;
    long count = 0;
    while ((rc = mdb_cursor_get(cursor, &key, &val, MDB_NEXT)) == 0) {
        fputs("K ", stdout);
        hex_print(stdout, (const unsigned char*)key.mv_data, key.mv_size);
        fputc('\n', stdout);
        fputs("V ", stdout);
        hex_print(stdout, (const unsigned char*)val.mv_data, val.mv_size);
        fputc('\n', stdout);
        ++count;
    }
    if (rc != MDB_NOTFOUND) {
        fprintf(stderr, "mdb_cursor_get: %s (%d)\n", mdb_strerror(rc), rc);
    }

    fprintf(stderr, "Dumped %ld entries from sub-db '%s'\n", count, argv[2]);
    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
    mdb_env_close(env);
    return rc == MDB_NOTFOUND ? 0 : 2;
}
