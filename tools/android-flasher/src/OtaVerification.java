package ru.ommesh.otg;

import java.io.IOException;
import java.util.Arrays;

/** Checks the running image on the original connection target, never sends another write command. */
final class OtaVerification {
    enum State { CONFIRMED, DIFFERENT_BUILD, WRONG_TARGET, UNKNOWN }

    static final class Expected {
        final int board, role, imageSize;
        final long build;
        final byte[] hashPrefix, nodeIdentity;
        final boolean signed, acknowledged;

        Expected(Ota.Device before, boolean signed, long build, int imageSize, byte[] hash, byte[] nodeIdentity) {
            this(before.board, before.role, signed, build, imageSize,
                Arrays.copyOf(hash, 8), nodeIdentity == null ? null : nodeIdentity.clone(), false);
        }

        private Expected(int board, int role, boolean signed, long build, int imageSize,
                         byte[] hashPrefix, byte[] nodeIdentity, boolean acknowledged) {
            this.board=board; this.role=role; this.signed=signed; this.build=build;
            this.imageSize=imageSize; this.hashPrefix=hashPrefix; this.nodeIdentity=nodeIdentity;
            this.acknowledged=acknowledged;
        }

        Expected acknowledged() {
            return new Expected(board, role, signed, build, imageSize, hashPrefix, nodeIdentity, true);
        }

        State compare(Ota.Device actual, byte[] actualIdentity) {
            if (actual == null || actual.board <= 0 || actual.role <= 0 || board <= 0 || role <= 0)
                return State.UNKNOWN;
            if (actual.board != board || actual.role != role) return State.WRONG_TARGET;
            if (nodeIdentity != null && actualIdentity == null) return State.UNKNOWN;
            if (nodeIdentity != null && !Arrays.equals(nodeIdentity, actualIdentity)) return State.WRONG_TARGET;
            if (!signed || build == 0 || actual.build == 0) return State.UNKNOWN;
            if ((actual.build & 0xffffffffL) != build) return State.DIFFERENT_BUILD;
            if (actual.runningSize <= 0 || actual.hash == null || Arrays.equals(actual.hash, new byte[8]))
                return State.UNKNOWN;
            return actual.runningSize == imageSize && Arrays.equals(hashPrefix, actual.hash)
                ? State.CONFIRMED : State.UNKNOWN;
        }
    }

    interface Probe { Observation read(long deadline) throws IOException; }

    static final class Observation {
        final String endpoint;
        final Ota.Device device;
        final byte[] identity;
        Observation(String endpoint, Ota.Device device, byte[] identity) {
            this.endpoint=endpoint; this.device=device; this.identity=identity;
        }
    }
    static final class Result {
        final State state;
        final Observation actual;
        Result(State state, Observation actual) { this.state=state; this.actual=actual; }
    }

    static Result await(Expected expected, Probe probe, int timeout, int retryDelay) {
        long deadline=System.nanoTime()+timeout*1000000L;
        Result last=new Result(State.UNKNOWN,null);
        while (!Thread.currentThread().isInterrupted() && System.nanoTime()<deadline) {
            try {
                long attemptDeadline=Math.min(deadline,System.nanoTime()+7000000000L);
                Observation actual=probe.read(attemptDeadline);
                State state=expected.compare(actual.device,actual.identity);
                if (state==State.CONFIRMED || state==State.WRONG_TARGET || !expected.signed || expected.build==0)
                    return new Result(state,actual);
                // Old build before the restart is possible. Only report a mismatch after all retries.
                last=new Result(state,actual);
            } catch (IOException | RuntimeException unavailable) {
                // Transport may not be back yet. A closed connection is not proof of failure.
            }
            try { Thread.sleep(Ota.budget(deadline,retryDelay)); }
            catch (IOException done) { break; }
            catch (InterruptedException stopped) { Thread.currentThread().interrupt(); break; }
        }
        return last;
    }

    private OtaVerification() {}
}
