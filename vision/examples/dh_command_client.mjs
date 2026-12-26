// Offline S-14 bridge: runs the real client against a Python-issued DH ticket.
// Game state and persistence adapters are in memory; no HTTP/UI/music playback.
import fs from 'node:fs';
import vm from 'node:vm';

const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const sandbox = {};
vm.runInNewContext(fs.readFileSync(new URL('../web/practice-command.js', import.meta.url), 'utf8'), sandbox);
const clone = value => JSON.parse(JSON.stringify(value));
let saved = {}, commits = 0, restoredCommits = 0;
const client = sandbox.PthovenPracticeCommand.createClient({
  state: input.state, policy: input.policy, now: () => input.client_now_ms,
  applyAtomic: () => { commits += 1; }, save: entries => { saved = clone(entries); },
});
const envelope = { clock_id: input.state.clock_id, expires_at_ms: input.client_expiry_ms,
  boundary: null, effective_attempt_ref: input.next_attempt };
const waiting = client.apply_command_and_ack(input.ticket, envelope);
const applied = client.apply_command_and_ack(input.ticket, { ...envelope, boundary: 'next_segment' });
const duplicate = client.apply_command_and_ack(input.ticket, { ...envelope, boundary: 'next_segment' });
const restored = sandbox.PthovenPracticeCommand.createClient({
  state: client.snapshot(), policy: input.policy, now: () => input.client_now_ms + 50,
  applyAtomic: () => { restoredCommits += 1; }, save: () => {}, restored: saved,
});
const restoredDuplicate = restored.apply_command_and_ack(input.ticket, { ...envelope, boundary: 'next_segment' });
process.stdout.write(JSON.stringify({ waiting, applied, duplicate, restored_duplicate: restoredDuplicate,
  commits, restored_commits: restoredCommits, state: client.snapshot(), probe: restored.probe(input.ticket.command_id) }));
