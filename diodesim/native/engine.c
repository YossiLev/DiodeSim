/*
 * Native bidirectional diode solver -- one call can advance whole round trips.
 *
 * Python owns every persistent field, carrier and delay array. This file writes
 * directly into that storage; it allocates only temporary FFT/work buffers.
 * native_backend.py supplies coefficients and synchronizes indices at callbacks.
 *
 * Model: local carrier recovery/saturation, complex gain/loss, lateral
 * diffraction, noise and delayed arm feedback. There is no coherent carrier
 * grating, material GVD, explicit material polarization or carrier diffusion.
 * Arm dispersion is a separate lumped filter, evaluated by Python on demand.
 *
 * Conceptual stages (noise sampling overlaps the diode update/diffraction):
 *   1. Refill any exhausted arm-filter cache.
 *   2. Draw independent complex noise for the two directions.
 *   3. Exchange facet fields with the delayed arms and extract output power.
 *   4. Update shared carriers; shift and amplify/phase-shift the two fields.
 *   5. Apply lateral diffraction inside the diode.
 *   6. Add noise, apply the numerical edge absorber and check for overflow.
 *   7. Compute observation fields and accumulate spatial diagnostics.
 *   8. Advance the clock; finalize round-trip statistics and report progress.
 *
 * Temporal sampling is dt = group_index * dz / (c*K), K=temporal_substeps.
 * K=1 is the reference scheme. With K>1, section planes keep K-sample field
 * histories, so light takes exactly K fine time steps between material planes.
 * Carrier populations still update every dt; spatial gain/diffraction are lumped
 * at section planes. This is a coarser longitudinal numerical approximation.
 * A round trip is nt steps, not merely nz or nz*K steps.
 */
#include <complex.h>
#include <omp.h>
#include <math.h>
#include <stdint.h>
#include <stddef.h>
#include "numpy/random/bitgen.h"
/* Linked from NumPy's sampler library; uses the existing checkpointable RNGs. */
extern void random_standard_normal_fill(bitgen_t *, ptrdiff_t, double *);
/* Python checks these before passing raw pointers across the ctypes boundary. */
int diodesim_abi_version(void) {return 12;}
const char *diodesim_numpy_version(void) {return DIODESIM_NUMPY_VERSION;}
extern const char fftw_version[];
const char *diodesim_fftw_version(void) {return fftw_version;}
#include <stdlib.h>
#include <string.h>
/* FFTW3 function declarations. These declarations need no Python/NumPy C API;
 * the random generator above separately uses NumPy's bitgen_t interface.
 */
typedef void *fftw_plan;
extern fftw_plan fftw_plan_many_dft(int,const int*,int,double complex*,const int*,int,int,double complex*,const int*,int,int,int,unsigned);
extern void fftw_execute(const fftw_plan);
extern void fftw_execute_dft(const fftw_plan, double complex *, double complex *);
extern void fftw_destroy_plan(fftw_plan);
extern void *fftw_malloc(size_t);
extern void fftw_free(void *);

/* One external-arm return path (a visit to a mirror and back).
 * buffer[index]: oldest raw field, about to leave the pure-delay ring.
 * history[hindex]: next write slot in the raw FIR input history.
 * cache[cindex]: next already-filtered/transversely propagated return field.
 * length/taps/block count time samples; each sample contains nx complex values.
 * In full mode, the FIR center delay is deducted from the pure-delay length.
 * In bypass mode, history/cache are unused. Python includes K-1 extra samples
 * per arm to account for the two chip half-section transits at that facet.
 */
typedef struct {double complex *buffer,*history,*cache; int length,taps,block,index,hindex,cindex,bypass;} Arm;
/* Python callback events:
 *   0 / 1: refill the left / right arm cache using overlap-save FFT filtering.
 *   3:     append completed-round-trip energy to the Python history list.
 *   4:     publish progress / service worker commands at a safe step boundary.
 * A nonzero callback result means Python recorded an exception: stop and unwind.
 */
typedef int (*callback)(int event);
/* Must match native_backend.State exactly, including order and C types.
 * nx/nz: lateral/longitudinal cells; nt: time samples in one cavity round trip.
 * step: absolute completed-step count, retained across calls/checkpoints.
 * dt: ps; dz: mm; extract: right-arm output POWER fraction; dx: micrometers.
 * arms[0]/rng[0] are left-arm / plus-noise; arms[1]/rng[1] are right / minus.
 */
typedef struct {
    int nx,nz,nt,threads,substeps,capture_bins,near_stride,near_slots,geometry,record_count,lossless; int64_t step;
    double dt,dz,noise,extract,dx;
    void *a[47]; Arm arms[2]; bitgen_t *rng[2]; callback call;
} State;
/* Persistent arrays passed through State.a (all contiguous, double precision).
 * Diode arrays are [nz][nx], flattened as i = z*nx + x; x varies fastest.
 *
 *  0 p, 1 m       complex forward (+z) and backward (-z) field envelopes.
 *  2 pop          shared normalized excited-carrier fraction N(z,x).
 *  3 output       complex output ring [nt][nx]; 4 outpower: sum_x |output|^2.
 *  5 profiles     last completed round-trip average intensities [8][nx].
 *  6 sums         intensity sums for the current partial round trip [8][nx].
 *  7 fields       most recent eight observation fields [8][nx].
 *  8 mom, 9 ms    completed/current moment sums [7][6], used for lateral M^2.
 * 10 stripe       electrical stripe mask [nx]; 11 edge: edge damping [nx].
 * 12 dif          diode diffraction multiplier in lateral k-space [nx].
 * 13 kx           lateral angular spatial frequencies [8][nx], in 1/meters.
 * 14 x            lateral coordinates [8][nx], in meters.
 * 15 r0           1/carrier recovery time [nz][nx], in 1/ps.
 * 16 sat          saturation scale [nz][nx], intensity*ps in normalized units.
 * 17 d0           pump/recovery source term [nz][nx], in 1/ps.
 * 18 absorb       0 in gain, 1 in absorber (a flag, not absorption strength).
 * 19 alpha        local amplitude-phase coupling factor [nz][nx].
 * 20 ga, 21 gb    net coefficient g = ga*N + gb, in 1/mm. The wrapper folds
 *                 stripe masking, internal loss and outside-stripe loss in here.
 * 22 lp, 23 rp    quadratic C phase on the two returning arm fields [nx].
 * 24 lb, 25 rb    half-arm B multipliers for mirror diagnostic proxies [nx].
 * 26 lc, 27 rcc   half-arm C phases for those mirror proxies [nx].
 * 28 / 29         plus/minus delay rings [K][nz][nx] for K>1 (empty for K=1).
 *                 At absolute step q, slot q%K contains plane fields from q-K.
 *                 p/m hold the latest plane fields, used for carrier saturation.
 * 30 / 31         strongest-event candidate scores / absolute steps.
 * 32 / 33         captured intensity/carrier maps / longitudinal score scratch.
 * 34              recent facet trace ring for near-diode reconstruction.
 * 35 / 36         complex one-way left/right mirror operators [nx][nx].
 *                 Returning full ABCD maps are applied in arm-cache refills.
 * 37 / 38 / 39    optional movie range starts/lengths/frame offsets [record_count].
 * 40              float32 movie frames [sum(lengths)][3][nz][nx], disk mapped.
 * 41              complex64 strongest-candidate fields [capture_bins][2][nz][nx].
 * 42              float32 movie phases [sum(lengths)][2][nz][nx], disk mapped.
 * 43              float32 point traces [nt][3][3]: total intensity, gain/SA N.
 * 44              int64 probe indices: three x, then beam/gain/absorber z.
 * 45 / 46         Fourier-screen completed/current intensity sums [2][nx].
 */
/* Squared envelope magnitude, not calibrated optical watts. */
static double power(double complex z) {return creal(z)*creal(z)+cimag(z)*cimag(z);}
/* Store the outgoing facet field and obtain this step's delayed return.
 * Full-mode cache refills happen BEFORE this function, in stage 1 below.
 */
static void arm_step(Arm *a,int nx,const double complex *in,double complex *out) {
    if(a->bypass) {
        /* Exact delay-only experiment: read before overwriting the oldest slot.
         * No FFT, dispersion, B/C map, or extra delay is introduced here.
         */
        memcpy(out,a->buffer+a->index*nx,nx*sizeof(*out));
        memcpy(a->buffer+a->index*nx,in,nx*sizeof(*in));
        a->index=(a->index+1)%a->length;
        return;
    }
    /* Retain the departing raw sample as overlap for a future FIR block. */
    if(a->taps>1) {
        memcpy(a->history+a->hindex*nx,a->buffer+a->index*nx,nx*sizeof(*in));
        a->hindex=(a->hindex+1)%a->taps;
    }
    memcpy(a->buffer+a->index*nx,in,nx*sizeof(*in));
    a->index=(a->index+1)%a->length;
    /* Filtering was precomputed from causally available stored samples. */
    memcpy(out,a->cache+a->cindex*nx,nx*sizeof(*in)); a->cindex++;
}
/* Update one independent longitudinal plane, then diffract both directions.
 * p/m and section histories remain read-only until ALL planes finish. The
 * carriers use latest p/m; incoming fields use the upstream history from K time
 * steps ago. Updating only material planes avoids K times as many local updates. FFTW new-array execution
 * is thread-safe; the shared plans are read-only and work rows do not overlap.
 */
static void diode_row(State *s, int z, double complex *work,
                      const double complex *li, const double complex *ri,
                      fftw_plan forward, fftw_plan backward) {
    int nx=s->nx,n=nx*s->nz,base=z*nx;
    const double complex *p=s->a[0],*m=s->a[1],*dif=s->a[12];
    int head=s->step%s->substeps;
    const double complex *source_p=s->substeps>1?(double complex *)s->a[28]+head*n:p;
    const double complex *source_m=s->substeps>1?(double complex *)s->a[29]+head*n:m;
    double *pop=s->a[2];
    const double *r0=s->a[15],*sat=s->a[16],*d0=s->a[17],*absorb=s->a[18];
    const double *alpha=s->a[19],*ga=s->a[20],*gb=s->a[21];
    for(int j=0;j<nx;j++) {
        int i=base+j;
        double stim=(power(p[i])+power(m[i]))/sat[i],rate=r0[i]+stim;
        double eq=(d0[i]+absorb[i]*stim)/rate,old=pop[i];
        pop[i]=eq+(old-eq)*exp(-rate*s->dt);
        double g=ga[i]*.5*(old+pop[i])+gb[i];
        double complex factor=cexp(.5*s->dz*g*(1-I*alpha[i]));
        work[i]=(z==0?li[j]:source_p[i-nx])*factor;
        work[n+i]=(z==s->nz-1?ri[j]:source_m[i+nx])*factor;
    }
    /* 5. Diode diffraction: transform along x, multiply each direction by
     * exp(-i*kx^2*dz_m/(2*k_vac*n_eff)), then inverse transform. Normalization
     * by nx happens later, together with noise addition and edge damping.
     */
    fftw_execute_dft(forward,work+base,work+base);
    for(int j=0;j<nx;j++) {
        work[base+j]*=dif[j];work[n+base+j]*=dif[j];
    }
    fftw_execute_dft(backward,work+base,work+base);
}

/* 2. Draw a direction's real block followed by its imaginary block. Keep the two
 * blocks separate until noise is applied: this avoids a complex packing pass.
 * These buffers never overlap diffraction work, so sampling can run concurrently.
 * Dividing by sqrt(2) in stage 6 gives unit expected squared complex magnitude.
 * NumPy's generator locks remain held and its draw order/state are preserved.
 */
static void draw_noise(State *s,int side,double *dest) {
    int n=s->nx*s->nz;
    random_standard_normal_fill(s->rng[side],n,dest);
    random_standard_normal_fill(s->rng[side],n,dest+n);
}

/* Advance 'steps' time steps, continuing the supplied state in place.
 * Returns 0 success, -1 allocation/FFT-plan failure, -2 Python callback failure,
 * or -3 non-finite field. The Python adapter translates failures to exceptions.
 */
int diodesim_advance(State *s,int64_t steps) {
    /* Setup A: give the pointer table short names for use in the hot loops. */
    int nx=s->nx,nz=s->nz,n=nx*nz,rc=0;
    double complex *p=s->a[0],*m=s->a[1],*output=s->a[3],*fields=s->a[7];
    double *pop=s->a[2],*outpower=s->a[4],*profiles=s->a[5],*sums=s->a[6],*mom=s->a[8],*ms=s->a[9];
    double *stripe=s->a[10],*edge=s->a[11],*kx=s->a[13],*x=s->a[14];
    double complex *lp=s->a[22],*rp=s->a[23],*lb=s->a[24],*rb=s->a[25],*lc=s->a[26],*rcc=s->a[27];
    /* Setup B: work holds both traveling fields (2*n complex values).
     * pn/mn each hold n real then n imaginary Gaussian values, without packing.
     * All are separate so the noise and material/FFT stages can run concurrently.
     * small/spec/deriv hold eight diagnostic rows each; spare capacity is reserved.
     */
    double complex *scratch=fftw_malloc((size_t)(4*n+30*nx)*sizeof(*scratch));
    if(!scratch) return -1;
    memset(scratch,0,(size_t)(4*n+30*nx)*sizeof(*scratch));
    double complex *work=scratch,*small=work+4*n,*spec=small+8*nx,*deriv=spec+8*nx;
    double *pn=(double *)(work+2*n),*mn=(double *)(work+3*n);
    /* Setup C: each diffraction execution transforms the TWO directions at
     * one z-plane, separated by n complex values. Plan execution is parallel
     * across planes, without FFTW's own threads. Odd nx can change alignment
     * between adjacent rows, so use FFTW_UNALIGNED only in that case.
     * Inverse FFTs are unnormalized and are divided by nx in stage 6.
     */
    int dim=nx;
    unsigned flags=64 | (nx%2?2:0); /* ESTIMATE, plus UNALIGNED for odd rows. */
    fftw_plan forward=fftw_plan_many_dft(1,&dim,2,work,NULL,1,n,work,NULL,1,n,-1,flags);
    fftw_plan backward=fftw_plan_many_dft(1,&dim,2,work,NULL,1,n,work,NULL,1,n,1,flags);
    fftw_plan sf=fftw_plan_many_dft(1,&dim,8,spec,NULL,1,nx,spec,NULL,1,nx,-1,64);
    fftw_plan sb=fftw_plan_many_dft(1,&dim,8,deriv,NULL,1,nx,deriv,NULL,1,nx,1,64);
    if(!forward||!backward||!sf||!sb) {rc=-1;goto done;}
    /* Main time loop: all persistent changes are made directly in Python's
     * arrays. Independent cell/RNG loops use OpenMP only on sufficiently large
     * grids. Noise and material/diffraction overlap, with an explicit barrier
     * before any old field value can be overwritten.
     */
    for(int64_t it=0;it<steps;it++) {
        /* 1. Refill arm caches only when exhausted (up to 1024 samples/block).
         * Python performs the temporal filter and arm B transform. This is
         * skipped entirely in delay-only mode; it is not a per-cell callback.
         */
        for(int side=0;side<2;side++) if(!s->arms[side].bypass && s->arms[side].cindex==s->arms[side].block)
            if(s->call(side)!=0) {rc=-2;goto done;}
        /* 3. Capture outgoing facet fields BEFORE changing the diode arrays.
         * lo = m(z=0), ro = p(z=L); li/ri are the two delayed returning fields.
         * Arm B propagation/filtering are already in their caches; apply the
         * remaining C phase here. All arm multipliers are identities in bypass.
         * Coupling fractions are power fractions, hence square-root amplitudes.
         * The assumed 0.995 mirror power return applies only in full-arm mode.
         */
        double complex *li=small+2*nx,*lo=small+3*nx,*ri=small+4*nx,*ro=small+5*nx,*out=small+6*nx;
        memcpy(lo,m,nx*sizeof(*lo)); memcpy(ro,p+(nz-1)*nx,nx*sizeof(*ro));
        arm_step(&s->arms[0],nx,lo,li); arm_step(&s->arms[1],nx,ro,ri);
        for(int j=0;j<nx;j++) {
            li[j]*=lp[j]*sqrt((s->arms[0].bypass||s->lossless)?1.0:.995); double complex before=ri[j]*rp[j];
            out[j]=sqrt(s->extract)*before; ri[j]=sqrt((1-s->extract)*((s->arms[1].bypass||s->lossless)?1.0:.995))*before;
        }
        /* 4. Shared carrier response and delayed section-plane propagation.
         * Intensity is |p|^2+|m|^2 from the OLD fields: no coherent cross term.
         * With intensity frozen during dt, solve analytically:
         *   dN/dt = d0 + absorb*stim - (r0+stim)*N, stim=intensity/sat.
         * Gain depletes toward a pumped equilibrium; absorption bleaches toward
         * excitation. Both directions act on this same local carrier variable.
         * Use the mean of old/new N for the local net gain/loss coefficient g.
         *
         * exp(dz*g/2) changes field amplitude (g is an intensity coefficient).
         * exp(-i*dz*alpha*g/2) supplies the model's carrier-dependent phase.
         * In this prototype alpha multiplies the full net g, including losses;
         * this is a phenomenological phase law, not explicit material GVD/Kerr.
         * Read the neighboring delayed field (K=1: OLD field) or facet input,
         * multiply by the local factor, and write to work. Leaving p/m and the
         * histories untouched makes the section updates independent
         * and avoids an in-place shift race between OpenMP threads.
         */
        /* Stages 2, 4 and 5 run concurrently. Two threads own the independent
         * PCG64 noise streams; remaining threads update/diffract z-planes.
         * A barrier is essential before stage 6: every old p/m value must have
         * been read before any thread replaces fields with their new values.
         * For small grids or <3 threads, ordinary work-sharing is cheaper.
         */
        int overflow=0;
        int team=n>=1024?s->threads:1;
        #pragma omp parallel num_threads(team) reduction(|:overflow)
        {
            int tid=omp_get_thread_num(),count=omp_get_num_threads();
            if(count>=3) {
                if(tid<2) draw_noise(s,tid,tid?mn:pn);
                else for(int z=tid-2;z<nz;z+=count-2)
                    diode_row(s,z,work,li,ri,forward,backward);
            } else {
                #pragma omp for schedule(static)
                for(int side=0;side<2;side++) draw_noise(s,side,side?mn:pn);
                #pragma omp for schedule(static)
                for(int z=0;z<nz;z++) diode_row(s,z,work,li,ri,forward,backward);
            }
            #pragma omp barrier
            /* 6. Normalize diffraction, add exactly the same complex noise
             * increments as before, damp numerical edges and check both field
             * components for non-finite values. RNG locks are held by Python.
             * Noise scales with sqrt(K*dt): fewer spatial injection sites carry
             * correspondingly larger variance, retaining total unsaturated
             * per-transit variance at a fixed fine temporal sampling interval.
             * Copy the new fields into the consumed history slot only after the
             * barrier; no other plane can still be reading that delayed slot.
             */
            #pragma omp for schedule(static)
            for(int z=0;z<nz;z++) {
                double row_total=0;
                for(int j=0;j<nx;j++) {
                    int i=z*nx+j;
                    double ns=s->noise*sqrt(s->dt*s->substeps)*sqrt(pop[i])*stripe[j];
                    double complex np=(pn[i]+I*pn[n+i])/sqrt(2.0);
                    double complex nm=(mn[i]+I*mn[n+i])/sqrt(2.0);
                    p[i]=(work[i]/nx+ns*np)*edge[j];m[i]=(work[n+i]/nx+ns*nm)*edge[j];
                    row_total+=power(p[i])+power(m[i]);
                    if(s->substeps>1) {
                        ((double complex *)s->a[28])[(s->step%s->substeps)*n+i]=p[i];
                        ((double complex *)s->a[29])[(s->step%s->substeps)*n+i]=m[i];
                    }
                    if(!isfinite(creal(p[i]))||!isfinite(cimag(p[i]))||!isfinite(creal(m[i]))||!isfinite(cimag(m[i]))) overflow=1;
                }
                ((double *)s->a[33])[z]=row_total;
            }
        }
        if(overflow) {rc=-3;goto done;}
        /* 6b. Rank total diode intensity at EVERY step, with no Python callback.
         * Rows were summed in the existing field update loop. Keep one paired
         * forward/backward/population snapshot per short temporal bin. Only copy
         * maps when that bin's record increases; Python chooses 3 separated
         * moments at the completed RT boundary. Arrays 30/31/32/33 are respectively
         * bin scores, absolute capture steps, maps [bins][3][nz][nx], row sums.
         */
        double *scores=s->a[30], *maps=s->a[32];
        int64_t *capture_steps=s->a[31];
        if(s->step%s->nt==0) for(int b=0;b<s->capture_bins;b++) {scores[b]=-1;capture_steps[b]=-1;}
        double total=0;
        for(int z=0;z<nz;z++) total+=((double *)s->a[33])[z];
        int slot=(s->step%s->nt)*s->capture_bins/s->nt;
        if(total>scores[slot]) {
            scores[slot]=total;capture_steps[slot]=s->step+1;
            double *dest=maps+(size_t)slot*3*n;
            for(int i=0;i<n;i++) {dest[i]=power(p[i]);dest[n+i]=power(m[i]);}
            memcpy(dest+2*n,pop,n*sizeof(double));
            float complex *cf=(float complex *)s->a[41]+(size_t)slot*2*n;
            for(int i=0;i<n;i++) {cf[i]=(float complex)p[i];cf[n+i]=(float complex)m[i];}
        }
        /* 7a. Construct diagnostic fields; these do not feed back into the
         * propagation. Linked geometry uses full one-way mirror operators;
         * legacy runs use symmetric half-B/half-C proxies. In bypass they
         * equal lo/ro. Mirror windows follow the outgoing facet samples.
         * The output far field is fftshift(FFT(output))/sqrt(nx), with energy-
         * preserving normalization. These diagnostic FFTs remain in bypass.
         */
        memset(spec,0,8*nx*sizeof(*spec));
        memcpy(spec,lo,nx*sizeof(*lo));memcpy(spec+nx,ro,nx*sizeof(*ro));
        memcpy(spec+7*nx,out,nx*sizeof(*out)); fftw_execute(sf);
        for(int j=0;j<nx;j++) {
            deriv[j]=spec[j]*lb[j]; deriv[nx+j]=spec[nx+j]*rb[j];
            small[j]=spec[7*nx+(j+(nx+1)/2)%nx]/sqrt(nx);
        }
        if(s->geometry) {
            /* Full one-way complex-field maps, on independently scaled mirror grids. */
            double complex *ml=s->a[35],*mr=s->a[36];
            for(int j=0;j<nx;j++) {
                double complex al=0,ar=0;
                for(int k=0;k<nx;k++) {al+=ml[j*nx+k]*lo[k];ar+=mr[j*nx+k]*ro[k];}
                fields[j]=al;fields[nx+j]=ar;
            }
        } else if(s->arms[0].bypass) {
            memcpy(fields,lo,nx*sizeof(*lo)); memcpy(fields+nx,ro,nx*sizeof(*ro));
        } else {
            memset(deriv+2*nx,0,6*nx*sizeof(*deriv)); fftw_execute(sb);
            for(int j=0;j<nx;j++) {fields[j]=deriv[j]/nx*lc[j];fields[nx+j]=deriv[nx+j]/nx*rcc[j];}
        }
        /* Observation-channel order (must match solver.CHANNELS):
         * left_mirror, right_mirror, left_in, left_out, right_in, right_out,
         * output_near, output_far. li/lo/ri/ro/out occupy consecutive scratch rows.
         */
        memcpy(fields+2*nx,li,5*nx*sizeof(*li));memcpy(fields+7*nx,small,nx*sizeof(*small));
        /* Bounded diagnostic history of the four facet fields in complex64. */
        if(s->step%s->near_stride==0) {
            size_t slot=(s->step/s->near_stride)%s->near_slots;
            float complex *trace=(float complex *)s->a[34]+slot*4*nx;
            for(int i=0;i<4*nx;i++) trace[i]=li[i];
        }
        /* 7b. Momentum operator K=-i*d/dx: FFT(field)*kx, then inverse FFT.
         * Accumulate moments of the temporal mixture, rather than averaging
         * instantaneous M^2 values. Only the first seven channels need moments;
         * all eight channels get intensity profiles.
         */
        memcpy(spec,fields,8*nx*sizeof(*spec));fftw_execute(sf);
        /* Ideal f/f lens system: [0 f; -1/f 0]. Reuse mirror-field FFTs;
         * accumulate intensity, never coherently average different times. */
        for(int i=0;i<2*nx;i++) ((double *)s->a[46])[i]+=power(spec[i])/nx;
        for(int i=0;i<8*nx;i++) deriv[i]=spec[i]*kx[i];
        fftw_execute(sb);
        /* 7c. Record this time slice at its absolute-step ring position.
         * outpower is sum_x |E|^2; Python includes dx and dt for energy units.
         */
        double op=0;
        for(int j=0;j<nx;j++) {output[(s->step%s->nt)*nx+j]=out[j]; op+=power(out[j]);}
        outpower[s->step%s->nt]=op;
        /* Moment columns: sum(I), sum(x*I), sum(x^2*I), sum(Re(E* K E)),
         * sum(|K E|^2), sum(x*Re(E* K E)); E* here denotes complex conjugation.
         * k-space normalization is handled by dividing the inverse FFT by nx.
         */
        for(int i=0;i<8*nx;i++) {
            int ch=i/nx,j=i%nx;double ii=power(fields[i]);sums[i]+=ii;
            if(ch<7) {double complex ke=deriv[i]/nx;double ek=creal(conj(fields[i])*ke);
                double *mm=ms+6*ch; mm[0]+=ii;mm[1]+=ii*x[i];mm[2]+=ii*x[i]*x[i];
                mm[3]+=ek;mm[4]+=power(ke);mm[5]+=ek*x[i];}
        }
        /* 8. Commit the completed time step. At each cavity round-trip boundary,
         * publish averaged profiles and summed moments, clear the accumulators,
         * then let Python append energy history. Every 64 steps within this
         * call, Python may publish scalar progress or acknowledge a pause request.
         * The worker enforces pause at a round-trip boundary; this C routine
         * otherwise advances exactly the requested step count.
         */
        /* Three local probes, sampled after this step's field/carrier update.
         * Constant work per time step; no lateral reductions or Python callbacks. */
        const int64_t *probe=s->a[44];
        float *trace=(float *)s->a[43]+(s->step%s->nt)*9;
        for(int j=0;j<3;j++) {
            int xprobe=probe[j], beam=probe[3]*nx+xprobe;
            trace[3*j]=(float)(power(p[beam])+power(m[beam]));
            trace[3*j+1]=(float)pop[probe[4]*nx+xprobe];
            trace[3*j+2]=(float)pop[probe[5]*nx+xprobe];
        }
        s->step++;
        /* Requested replay only: save every dt in up to three short windows.
         * Ordinary runs have record_count=0 and allocate no movie storage. */
        for(int clip=0;clip<s->record_count;clip++) {
            int64_t start=((int64_t *)s->a[37])[clip], length=((int64_t *)s->a[38])[clip];
            if(s->step>=start && s->step<start+length) {
                int64_t frame=((int64_t *)s->a[39])[clip]+s->step-start;
                float *dest=(float *)s->a[40]+frame*3*n;
                float *ph=(float *)s->a[42]+frame*2*n;
                for(int i=0;i<n;i++) {
                    dest[i]=(float)power(p[i]);dest[n+i]=(float)power(m[i]);dest[2*n+i]=(float)pop[i];
                    double pp=atan2(cimag(p[i]),creal(p[i])),pm=atan2(cimag(m[i]),creal(m[i]));
                    ph[i]=(float)(pp<0?pp+6.283185307179586:pp);
                    ph[n+i]=(float)(pm<0?pm+6.283185307179586:pm);
                }
            }
        }
        if(s->step%s->nt==0) {
            for(int i=0;i<8*nx;i++) {profiles[i]=sums[i]/s->nt;sums[i]=0;}
            for(int i=0;i<2*nx;i++) {
                ((double *)s->a[45])[i]=((double *)s->a[46])[i]/s->nt;
                ((double *)s->a[46])[i]=0;
            }
            memcpy(mom,ms,42*sizeof(double));memset(ms,0,42*sizeof(double));
            if(s->call(3)!=0) {rc=-2;goto done;}
        }
        if((it+1)%64==0 && s->call(4)!=0) {rc=-2;goto done;}
    }
done:
    /* Release only temporary C resources. Persistent state remains owned by
     * Python for the next call or checkpoint, including on an error return.
     */
    if(forward) fftw_destroy_plan(forward);
    if(backward) fftw_destroy_plan(backward);
    if(sf) fftw_destroy_plan(sf);
    if(sb) fftw_destroy_plan(sb);
    fftw_free(scratch); return rc;
}
