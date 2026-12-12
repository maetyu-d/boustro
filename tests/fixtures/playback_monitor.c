// Monitor the music (left) and a continuous 997 Hz pilot (right) on BlackHole 2ch.
// The real-time callback allocates no memory and writes no files.
#include <CoreAudio/CoreAudio.h>
#include <CoreFoundation/CoreFoundation.h>
#include <math.h>
#include <signal.h>
#include <stdio.h>
#include <unistd.h>

typedef struct {
    double coefficient, previous, previous2, expected_time, peak;
    unsigned long frames, pilot_frames, quiet_run, missing_frames;
    unsigned long phase_errors, timestamp_gaps, invalid_samples;
} Measurement;

static volatile sig_atomic_t stopping;
static void stop_monitor(int sig) { stopping = 1; }

static OSStatus measure(AudioDeviceID device, const AudioTimeStamp *now,
                        const AudioBufferList *input, const AudioTimeStamp *time,
                        AudioBufferList *output, const AudioTimeStamp *output_time, void *context) {
    Measurement *m = context;
    if (!input->mNumberBuffers || !input->mBuffers[0].mData) return noErr;
    AudioBuffer first = input->mBuffers[0];
    const float *left = first.mData, *right;
    unsigned stride = first.mNumberChannels;
    if (stride == 2) right = left + 1;
    else if (stride == 1 && input->mNumberBuffers == 2 && input->mBuffers[1].mData)
        right = input->mBuffers[1].mData;
    else {
        m->invalid_samples++;
        return noErr;
    }
    unsigned frames = first.mDataByteSize / (sizeof(float) * stride);
    if (m->frames && fabs(time->mSampleTime - m->expected_time) > 0.1) m->timestamp_gaps++;
    m->expected_time = time->mSampleTime + frames;
    m->frames += frames;
    for (unsigned i = 0; i < frames; i++) {
        double x = left[i * stride], y = right[i * stride];
        if (!isfinite(x) || !isfinite(y)) m->invalid_samples++;
        if (m->pilot_frames || fabs(y) > 0.001) {
            m->pilot_frames++;
            // A sinusoid follows this recurrence for every pair of adjacent samples.
            if (m->pilot_frames > 4 &&
                fabs(y - m->coefficient * m->previous + m->previous2) > 0.001)
                m->phase_errors++;
            if (fabs(y) < 1e-7) m->quiet_run++;
            else {
                if (m->quiet_run >= 4) m->missing_frames += m->quiet_run;
                m->quiet_run = 0;
            }
            // Exclude the opening count-in from the test for actual music.
            if (m->pilot_frames > 48000 * 5) m->peak = fmax(m->peak, fabs(x));
        }
        m->previous2 = m->previous;
        m->previous = y;
    }
    return noErr;
}

static AudioDeviceID loopback(void) {
    AudioObjectPropertyAddress key = {kAudioHardwarePropertyDevices,
        kAudioObjectPropertyScopeGlobal, kAudioObjectPropertyElementMain};
    AudioDeviceID devices[128];
    UInt32 size = sizeof(devices);
    if (AudioObjectGetPropertyData(kAudioObjectSystemObject, &key, 0, NULL, &size, devices)) return 0;
    key.mSelector = kAudioObjectPropertyName;
    for (unsigned i = 0; i < size / sizeof(devices[0]); i++) {
        CFStringRef name;
        UInt32 bytes = sizeof(name);
        if (AudioObjectGetPropertyData(devices[i], &key, 0, NULL, &bytes, &name)) continue;
        int match = CFEqual(name, CFSTR("BlackHole 2ch"));
        CFRelease(name);
        if (match) return devices[i];
    }
    return 0;
}

int main(void) {
    AudioDeviceID device = loopback();
    AudioObjectPropertyAddress key = {kAudioDevicePropertyStreamFormat,
        kAudioObjectPropertyScopeInput, kAudioObjectPropertyElementMain};
    AudioStreamBasicDescription format;
    UInt32 size = sizeof(format);
    if (!device || AudioObjectGetPropertyData(device, &key, 0, NULL, &size, &format)
        || format.mSampleRate != 48000 || format.mChannelsPerFrame != 2
        || !(format.mFormatFlags & kAudioFormatFlagIsFloat) || format.mBitsPerChannel != 32) {
        fprintf(stderr, "Set BlackHole 2ch to 48 kHz stereo float for the playback check.\n");
        return 1;
    }
    Measurement result = {.coefficient = 2 * cos(2 * M_PI * 997 / format.mSampleRate)};
    AudioDeviceIOProcID callback;
    signal(SIGTERM, stop_monitor);
    if (AudioDeviceCreateIOProcID(device, measure, &result, &callback)
        || AudioDeviceStart(device, callback)) return 1;
    puts("Ready");
    fflush(stdout);
    while (!stopping) usleep(50000);
    AudioDeviceStop(device, callback);
    AudioDeviceDestroyIOProcID(device, callback);
    if (result.quiet_run >= 4) result.missing_frames += result.quiet_run;
    printf("{\"pilot_frames\":%lu,\"missing_frames\":%lu,\"phase_errors\":%lu,"
           "\"device_gaps\":%lu,\"invalid_samples\":%lu,\"music_peak\":%.8f}\n",
           result.pilot_frames, result.missing_frames, result.phase_errors,
           result.timestamp_gaps, result.invalid_samples, result.peak);
    return 0;
}
