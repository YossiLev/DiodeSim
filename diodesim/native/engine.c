/* Native time loop. Array storage belongs to Python; FFTW uses scratch only. */
#include <complex.h>
#include <math.h>
#include <stdint.h>
#include <stddef.h>
#include "numpy/random/bitgen.h"
extern void random_standard_normal_fill(bitgen_t *, ptrdiff_t, double *);
int diodesim_abi_version(void) {return 1;}
const char *diodesim_numpy_version(void) {return DIODESIM_NUMPY_VERSION;}
extern const char fftw_version[];
const char *diodesim_fftw_version(void) {return fftw_version;}
#include <stdlib.h>
#include <string.h>
/* Stable FFTW3 C ABI; no NumPy or Python ABI dependency. */
typedef void *fftw_plan;
extern fftw_plan fftw_plan_many_dft(int,const int*,int,double complex*,const int*,int,int,double complex*,const int*,int,int,int,unsigned);
extern void fftw_execute(const fftw_plan);
extern void fftw_destroy_plan(fftw_plan);
extern void *fftw_malloc(size_t);
extern void fftw_free(void *);

typedef struct {double complex *buffer,*history,*cache; int length,taps,block,index,hindex,cindex;} Arm;
typedef int (*callback)(int event);
typedef struct {
    int nx,nz,nt,threads; int64_t step;
    double dt,dz,noise,extract,dx;
    void *a[28]; Arm arms[2]; bitgen_t *rng[2]; callback call;
} State;
/* a: fields +/-; carriers; output; output_power; profiles; profile_sums;
   last_fields; moments; moment_sums; stripe; edge; diffraction; kx; x;
   rate0; sat; drive0; absorber; alpha; gain_a; gain_b;
   left_phase; right_phase; mirror_left_B; mirror_right_B;
   mirror_left_C; mirror_right_C. */
static double power(double complex z) {return creal(z)*creal(z)+cimag(z)*cimag(z);}
static void arm_step(Arm *a,int nx,const double complex *in,double complex *out) {
    if(a->taps>1) {
        memcpy(a->history+a->hindex*nx,a->buffer+a->index*nx,nx*sizeof(*in));
        a->hindex=(a->hindex+1)%a->taps;
    }
    memcpy(a->buffer+a->index*nx,in,nx*sizeof(*in));
    a->index=(a->index+1)%a->length;
    memcpy(out,a->cache+a->cindex*nx,nx*sizeof(*in)); a->cindex++;
}
/* Returns 0 success, -1 allocation, -2 callback, -3 non-finite field. */
int diodesim_advance(State *s,int64_t steps) {
    int nx=s->nx,nz=s->nz,n=nx*nz,rc=0;
    double complex *p=s->a[0],*m=s->a[1],*output=s->a[3],*fields=s->a[7];
    double *pop=s->a[2],*outpower=s->a[4],*profiles=s->a[5],*sums=s->a[6],*mom=s->a[8],*ms=s->a[9];
    double *stripe=s->a[10],*edge=s->a[11],*kx=s->a[13],*x=s->a[14];
    double *r0=s->a[15],*sat=s->a[16],*d0=s->a[17],*absorb=s->a[18],*alpha=s->a[19],*ga=s->a[20],*gb=s->a[21];
    double complex *dif=s->a[12],*lp=s->a[22],*rp=s->a[23],*lb=s->a[24],*rb=s->a[25],*lc=s->a[26],*rcc=s->a[27];
    double complex *scratch=fftw_malloc((size_t)(6*n+30*nx)*sizeof(*scratch));
    if(!scratch) return -1;
    memset(scratch,0,(size_t)(6*n+30*nx)*sizeof(*scratch));
    double complex *work=scratch,*factor=work+2*n,*pn=factor+n,*mn=pn+n,*small=mn+n,*spec=small+8*nx,*deriv=spec+8*nx;
    int dim=nx;
    fftw_plan forward=fftw_plan_many_dft(1,&dim,2*nz,work,NULL,1,nx,work,NULL,1,nx,-1,64);
    fftw_plan backward=fftw_plan_many_dft(1,&dim,2*nz,work,NULL,1,nx,work,NULL,1,nx,1,64);
    fftw_plan sf=fftw_plan_many_dft(1,&dim,8,spec,NULL,1,nx,spec,NULL,1,nx,-1,64);
    fftw_plan sb=fftw_plan_many_dft(1,&dim,8,deriv,NULL,1,nx,deriv,NULL,1,nx,1,64);
    if(!forward||!backward||!sf||!sb) {rc=-1;goto done;}
    for(int64_t it=0;it<steps;it++) {
        for(int side=0;side<2;side++) if(s->arms[side].cindex==s->arms[side].block)
            if(s->call(side)!=0) {rc=-2;goto done;}
        /* Same NumPy normal sampler, state and real-then-imag draw order.
           Scratch work is free until diffraction; no temporary NumPy arrays. */
        #pragma omp parallel for num_threads(s->threads) if(n>=4096)
        for(int side=0;side<2;side++) {
            double *normal=(double *)(work+side*n);
            random_standard_normal_fill(s->rng[side],n,normal);
            random_standard_normal_fill(s->rng[side],n,normal+n);
            double complex *dest=side?mn:pn;
            for(int i=0;i<n;i++) dest[i]=(normal[i]+I*normal[n+i])/sqrt(2.0);
        }
        double complex *li=small+2*nx,*lo=small+3*nx,*ri=small+4*nx,*ro=small+5*nx,*out=small+6*nx;
        memcpy(lo,m,nx*sizeof(*lo)); memcpy(ro,p+(nz-1)*nx,nx*sizeof(*ro));
        arm_step(&s->arms[0],nx,lo,li); arm_step(&s->arms[1],nx,ro,ri);
        for(int j=0;j<nx;j++) {
            li[j]*=lp[j]*sqrt(.995); double complex before=ri[j]*rp[j];
            out[j]=sqrt(s->extract)*before; ri[j]=sqrt((1-s->extract)*.995)*before;
        }
        #pragma omp parallel for num_threads(s->threads) if(n>=4096)
        for(int i=0;i<n;i++) {
            int j=i%nx;
            double stim=(power(p[i])+power(m[i]))/sat[i],rate=r0[i]+stim;
            double eq=(d0[i]+absorb[i]*stim)/rate,old=pop[i];
            pop[i]=eq+(old-eq)*exp(-rate*s->dt);
            double g=ga[i]*.5*(old+pop[i])+gb[i];
            factor[i]=cexp(.5*s->dz*g*(1-I*alpha[i]));
            work[i]=(i<nx?li[j]:p[i-nx])*factor[i];
            work[n+i]=(i>=n-nx?ri[j]:m[i+nx])*factor[i];
        }
        fftw_execute(forward);
        #pragma omp parallel for num_threads(s->threads) if(n>=4096)
        for(int i=0;i<2*n;i++) work[i]*=dif[i%nx];
        fftw_execute(backward);
        int overflow=0;
        #pragma omp parallel for num_threads(s->threads) if(n>=4096) reduction(|:overflow)
        for(int i=0;i<n;i++) {
            int j=i%nx; double ns=s->noise*sqrt(s->dt)*sqrt(pop[i])*stripe[j];
            p[i]=(work[i]/nx+ns*pn[i])*edge[j]; m[i]=(work[n+i]/nx+ns*mn[i])*edge[j];
            if(!isfinite(creal(p[i]))||!isfinite(cimag(p[i]))||!isfinite(creal(m[i]))||!isfinite(cimag(m[i]))) {overflow=1;}
        }
        if(overflow) {rc=-3;goto done;}
        /* Mirror half-arm maps, output far field and all second moments. */
        memset(spec,0,8*nx*sizeof(*spec));
        memcpy(spec,lo,nx*sizeof(*lo));memcpy(spec+nx,ro,nx*sizeof(*ro));
        memcpy(spec+7*nx,out,nx*sizeof(*out)); fftw_execute(sf);
        for(int j=0;j<nx;j++) {
            deriv[j]=spec[j]*lb[j]; deriv[nx+j]=spec[nx+j]*rb[j];
            small[j]=spec[7*nx+(j+(nx+1)/2)%nx]/sqrt(nx);
        }
        memset(deriv+2*nx,0,6*nx*sizeof(*deriv)); fftw_execute(sb);
        for(int j=0;j<nx;j++) {fields[j]=deriv[j]/nx*lc[j];fields[nx+j]=deriv[nx+j]/nx*rcc[j];}
        memcpy(fields+2*nx,li,5*nx*sizeof(*li));memcpy(fields+7*nx,small,nx*sizeof(*small));
        memcpy(spec,fields,8*nx*sizeof(*spec));fftw_execute(sf);
        for(int i=0;i<8*nx;i++) deriv[i]=spec[i]*kx[i%nx];
        fftw_execute(sb);
        double op=0;
        for(int j=0;j<nx;j++) {output[(s->step%s->nt)*nx+j]=out[j]; op+=power(out[j]);}
        outpower[s->step%s->nt]=op;
        for(int i=0;i<8*nx;i++) {
            int ch=i/nx,j=i%nx;double ii=power(fields[i]);sums[i]+=ii;
            if(ch<7) {double complex ke=deriv[i]/nx;double ek=creal(conj(fields[i])*ke);
                double *mm=ms+6*ch; mm[0]+=ii;mm[1]+=ii*x[j];mm[2]+=ii*x[j]*x[j];
                mm[3]+=ek;mm[4]+=power(ke);mm[5]+=ek*x[j];}
        }
        s->step++;
        if(s->step%s->nt==0) {
            for(int i=0;i<8*nx;i++) {profiles[i]=sums[i]/s->nt;sums[i]=0;}
            memcpy(mom,ms,42*sizeof(double));memset(ms,0,42*sizeof(double));
            if(s->call(3)!=0) {rc=-2;goto done;}
        }
        if((it+1)%64==0 && s->call(4)!=0) {rc=-2;goto done;}
    }
done:
    if(forward) fftw_destroy_plan(forward);
    if(backward) fftw_destroy_plan(backward);
    if(sf) fftw_destroy_plan(sf);
    if(sb) fftw_destroy_plan(sb);
    fftw_free(scratch); return rc;
}
