#!/usr/bin/env node

import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';

function parseArgs(argv) {
    const result = {};
    for (let i = 0; i < argv.length; ++i) {
        const arg = argv[i];
        if (arg === '--add-bot' || arg === '--dry-run' || arg === '--help') {
            result[arg.slice(2)] = true;
            continue;
        }
        if (!arg.startsWith('--') || i + 1 >= argv.length)
            throw new Error(`Invalid argument: ${arg}`);
        result[arg.slice(2)] = argv[++i];
    }
    return result;
}

function usage() {
    return `Usage:
  node send_mr_review.mjs --chat-id oc_xxx --reviewer "Display Name" \\
    --mr-url URL --mr-title TITLE [--details TEXT] [--add-bot] [--dry-run]

Options:
  --reviewer-id ou_xxx  Use a known reviewer open_id instead of --reviewer.
  --add-bot             Add the Codex bot to the group before sending.
                        Use only after explicit user approval.
  --dry-run             Resolve and preview without adding or sending.`;
}

function findCliEntry() {
    const candidates = [];
    if (process.env.APPDATA) {
        candidates.push(path.join(process.env.APPDATA, 'npm', 'node_modules', '@larksuite', 'cli', 'scripts', 'run.js'));
    }
    if (process.env.USERPROFILE) {
        candidates.push(path.join(process.env.USERPROFILE, 'AppData', 'Roaming', 'npm', 'node_modules', '@larksuite', 'cli', 'scripts', 'run.js'));
    }
    for (const candidate of candidates) {
        if (fs.existsSync(candidate))
            return candidate;
    }
    throw new Error('Cannot locate the lark-cli Node entry point. Install lark-cli or update findCliEntry().');
}

const cliEntry = findCliEntry();

function parseEnvelope(stdout, stderr) {
    for (const text of [stdout, stderr]) {
        const start = text.indexOf('{');
        if (start === -1)
            continue;
        try {
            return JSON.parse(text.slice(start));
        } catch {
            // Try the other stream before reporting the raw output.
        }
    }
    throw new Error(`lark-cli returned non-JSON output:\n${stdout}\n${stderr}`);
}

function runLark(args) {
    const proc = spawnSync(process.execPath, [cliEntry, ...args], {
        encoding: 'utf8',
        env: {
            ...process.env,
            LARKSUITE_CLI_NO_UPDATE_NOTIFIER: '1',
            LARKSUITE_CLI_NO_SKILLS_NOTIFIER: '1',
        },
    });
    if (proc.error)
        throw proc.error;
    const envelope = parseEnvelope(proc.stdout ?? '', proc.stderr ?? '');
    if (proc.status !== 0 || envelope.ok === false) {
        const error = new Error(envelope.error?.message ?? `lark-cli exited with ${proc.status}`);
        error.envelope = envelope;
        throw error;
    }
    return envelope;
}

function listMembers(chatId, memberType) {
    const envelope = runLark([
        'im', '+chat-members-list',
        '--chat-id', chatId,
        '--member-types', memberType,
        '--page-all', '--page-limit', '0',
        '--as', 'user', '--format', 'json',
    ]);
    if (envelope.data.truncations?.length)
        throw new Error('Incomplete group member list. Verify membership before sending.');
    return memberType === 'bot' ? envelope.data.bots : envelope.data.users;
}

function getChat(chatId) {
    const envelope = runLark([
        'im', 'chats', 'get',
        '--params', JSON.stringify({ chat_id: chatId, user_id_type: 'open_id' }),
        '--as', 'user', '--format', 'json',
    ]);
    return envelope.data;
}

function normalize(value) {
    return value.trim().toLocaleLowerCase().replace(/\s+/g, '');
}

function resolveReviewer(users, args) {
    if (args['reviewer-id']) {
        const match = users.find(user => user.member_id === args['reviewer-id']);
        if (!match)
            throw new Error(`Reviewer ${args['reviewer-id']} is not a member of the target chat.`);
        return match;
    }

    if (!args.reviewer)
        throw new Error('Provide --reviewer or --reviewer-id.');

    const wanted = normalize(args.reviewer);
    const exact = users.filter(user => normalize(user.name) === wanted);
    if (exact.length === 1)
        return exact[0];

    throw new Error('Reviewer is missing or ambiguous. Supply an exact group name or --reviewer-id.');
}

function buildPost(reviewer, args) {
    const details = args.details ? `（${args.details}）` : '';
    return {
        zh_cn: {
            title: '',
            content: [[
                { tag: 'at', user_id: reviewer.member_id, user_name: reviewer.name },
                { tag: 'text', text: ' 麻烦帮忙 review 一下这个 MR：' },
                { tag: 'a', text: `[Merge Request] ${args['mr-title']}`, href: args['mr-url'] },
                { tag: 'text', text: details },
            ]],
        },
    };
}

function addBot(chatId, appId) {
    return runLark([
        'im', 'chat.members', 'create',
        '--params', JSON.stringify({ chat_id: chatId, member_id_type: 'app_id', succeed_type: 2 }),
        '--data', JSON.stringify({ id_list: [appId] }),
        '--as', 'user', '--format', 'json',
    ]);
}

function main() {
    const args = parseArgs(process.argv.slice(2));
    if (args.help) {
        console.log(usage());
        return;
    }
    for (const required of ['chat-id', 'mr-url', 'mr-title']) {
        if (!args[required])
            throw new Error(`Missing --${required}.\n${usage()}`);
    }

    const auth = runLark(['auth', 'status', '--json', '--verify']);
    if (!auth.identities?.user?.verified)
        throw new Error('A verified Feishu user identity is required to inspect group membership.');
    if (!auth.identities?.bot?.verified)
        throw new Error('A verified Feishu bot identity is required to send the review invitation.');

    const chat = getChat(args['chat-id']);
    const reviewer = resolveReviewer(listMembers(args['chat-id'], 'user'), args);
    const appId = auth.appId;
    if (!appId || !reviewer.member_id)
        throw new Error('Missing bot app ID or reviewer open ID.');
    const appName = auth.identities.bot.appName ?? 'Codex';
    let bots = listMembers(args['chat-id'], 'bot');
    let botPresent = bots.some(bot => bot.app_id === appId);
    let botAdded = false;

    const post = buildPost(reviewer, args);
    if (args['dry-run']) {
        console.log(JSON.stringify({
            ok: true,
            dry_run: true,
            chat: { id: args['chat-id'], name: chat.name ?? null },
            reviewer: { id: reviewer.member_id, name: reviewer.name },
            sending_identity: 'bot',
            bot: { app_id: appId, name: appName },
            bot_present: botPresent,
            would_add_bot: !botPresent && Boolean(args['add-bot']),
            mention_payload_present: post.zh_cn.content[0][0].tag === 'at',
            mention_verified: null,
            post,
        }, null, 2));
        return;
    }

    if (!botPresent) {
        if (!args['add-bot']) {
            console.log(JSON.stringify({
                ok: false,
                error: 'bot_not_in_chat',
                requires_confirmation: true,
                chat_id: args['chat-id'],
                bot: { app_id: appId, name: appName },
                hint: 'Ask for explicit approval to add the bot, then rerun with --add-bot.',
            }, null, 2));
            process.exitCode = 3;
            return;
        }
        addBot(args['chat-id'], appId);
        botAdded = true;
        bots = listMembers(args['chat-id'], 'bot');
        botPresent = bots.some(bot => bot.app_id === appId);
        if (!botPresent)
            throw new Error('Feishu accepted the add-bot request, but the bot is still absent from the group.');
    }

    const key = `mr-review-${createHash('sha256')
        .update(`${args['chat-id']}\n${reviewer.member_id}\n${args['mr-url']}`)
        .digest('hex').slice(0, 24)}`;

    const sent = runLark([
        'im', '+messages-send',
        '--chat-id', args['chat-id'],
        '--msg-type', 'post',
        '--content', JSON.stringify(post),
        '--idempotency-key', key,
        '--as', 'bot', '--format', 'json',
    ]);
    const messageId = sent.data.message_id;
    let message;
    let verificationError;
    try {
        if (!messageId)
            throw new Error('Send returned no message ID.');
        const fetched = runLark([
            'im', '+messages-mget',
            '--message-ids', messageId,
            '--no-reactions', '--as', 'bot', '--format', 'json',
        ]);
        message = fetched.data.messages?.find(item => item.message_id === messageId);
    } catch (error) {
        verificationError = error.message;
    }
    const mentionVerified = Boolean(message?.mentions?.some(mention => mention.id === reviewer.member_id));

    console.log(JSON.stringify({
        ok: mentionVerified,
        mention_verified: mentionVerified,
        verification_error: verificationError,
        message_id: messageId,
        message_app_link: message?.message_app_link ?? null,
        chat: { id: args['chat-id'], name: chat.name ?? null },
        reviewer: { id: reviewer.member_id, name: reviewer.name },
        sending_identity: 'bot',
        bot: { app_id: appId, name: appName },
        bot_added: botAdded,
        hint: mentionVerified ? undefined : 'Mention verification failed. Ask before recalling or resending this message.',
    }, null, 2));
    if (!mentionVerified)
        process.exitCode = 4;
}

try {
    main();
} catch (error) {
    console.error(JSON.stringify({
        ok: false,
        error: error.message,
        lark_error: error.envelope?.error,
    }, null, 2));
    process.exitCode = 1;
}
