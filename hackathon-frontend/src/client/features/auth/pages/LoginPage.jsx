import { useEffect, useRef, useState } from 'react';
import { zodResolver } from '@hookform/resolvers/zod';
import { ArrowLeft, ArrowUpLeft, AtSign, CheckCircle2, LockKeyhole, UserRound } from 'lucide-react';
import { useDispatch } from 'react-redux';
import { useForm } from 'react-hook-form';
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { z } from 'zod';

import { apiSlice } from '@/app/api/apiSlice';
import { useGuestLoginMutation, useLoginMutation, useRequestAccountMutation } from '@/app/api/authApi';
import { routesConfig } from '@/routes/constants';
import {
    Form, FormControl, FormField, FormItem, FormLabel, FormMessage,
} from '@/shared/components/ui/form';
import { Input } from '@/shared/components/ui/input';
import { authErrorMessage, useAuth } from '@/shared/hooks/useAuth';
import AuthSnowfall from '../components/AuthSnowfall';

const loginSchema = z.object({
    username: z.string().trim().toLowerCase().min(3).max(32).regex(/^[a-z0-9._-]+$/),
    password: z.string().min(8).max(128),
});

const requestSchema = z.object({
    username: z.string().trim().toLowerCase().min(3, 'Use at least 3 characters.').max(32)
        .regex(/^[a-z0-9._-]+$/, 'Use lowercase letters, numbers, dots, underscores or hyphens.'),
    display_name: z.string().trim().min(1, 'Enter your name.').max(80)
        .refine((value) => !/^[=+\-@]/.test(value) && !value.includes('|'), 'Name cannot start with =, +, - or @ or contain |.'),
    email: z.string().trim().min(1, 'Enter your email address.').pipe(z.email('Enter a valid email address.').max(254)),
    password: z.string().min(8, 'Use at least 8 characters.').max(128),
    confirm: z.string(),
}).refine((values) => values.password === values.confirm, {
    path: ['confirm'], message: 'Passwords do not match.',
});

const inputClassName = 'h-12 rounded border-0 bg-[#1f2029] pl-[55px] pr-5 text-sm font-medium tracking-wide text-[#c4c3ca] shadow-[0_4px_8px_rgba(21,21,21,0.2)] placeholder:text-[#c4c3ca]/70 placeholder:transition-opacity focus:placeholder:opacity-0 focus-visible:ring-1 focus-visible:ring-[#ffeba7]/70 focus-visible:ring-offset-0';
const iconClassName = 'pointer-events-none absolute left-[18px] top-0 grid h-12 place-items-center text-[#ffeba7]';
const actionClassName = 'inline-flex min-h-11 items-center justify-center rounded bg-[#ffeba7] px-[30px] text-xs font-semibold uppercase tracking-[1px] text-[#102770] shadow-[0_8px_24px_rgba(255,235,167,0.2)] transition-colors hover:bg-[#102770] hover:text-[#ffeba7] hover:shadow-[0_8px_24px_rgba(16,39,112,0.2)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#ffeba7] disabled:cursor-not-allowed disabled:opacity-60';
const linkButtonClassName = 'text-sm font-medium text-[#c4c3ca] transition-colors hover:text-[#ffeba7] focus-visible:rounded focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#ffeba7] disabled:cursor-not-allowed disabled:opacity-60';
const switchLabelClassName = 'px-3 text-sm font-bold uppercase tracking-[0.18em] transition-colors focus-visible:rounded focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#ffeba7]';

function AuthField({ form, name, label, placeholder, autoComplete, icon: Icon, type = 'text', inputRef }) {
    return (
        <FormField
            control={form.control}
            name={name}
            render={({ field }) => (
                <FormItem className="space-y-1.5">
                    <FormLabel className="sr-only">{label}</FormLabel>
                    <div className="relative">
                        <span aria-hidden="true" className={iconClassName}><Icon className="h-5 w-5" /></span>
                        <FormControl>
                            <Input
                                {...field}
                                ref={(node) => {
                                    field.ref(node);
                                    if (inputRef) inputRef.current = node;
                                }}
                                type={type}
                                autoComplete={autoComplete}
                                placeholder={placeholder || label}
                                className={inputClassName}
                                onChange={(event) => field.onChange(name === 'username' ? event.target.value.toLowerCase() : event.target.value)}
                            />
                        </FormControl>
                    </div>
                    <FormMessage className="text-[#ffb4ad]" />
                </FormItem>
            )}
        />
    );
}

export default function LoginPage() {
    const { pathname } = useLocation();
    const isSignUp = pathname === routesConfig.request_account;
    const [params] = useSearchParams();
    const next = params.get('next');
    const query = next !== null ? `?next=${encodeURIComponent(next)}` : '';
    const destination = next?.startsWith('/') && !next.startsWith('//') && !next.includes('\\') &&
        !/[\r\n]/.test(next) ? next : routesConfig.homepage;
    const { isAuthenticated, isLoading } = useAuth();
    const [login, { isLoading: loggingIn }] = useLoginMutation();
    const [guestLogin, { isLoading: guestLoggingIn }] = useGuestLoginMutation();
    const [requestAccount, { isLoading: requesting }] = useRequestAccountMutation();
    const [loginError, setLoginError] = useState('');
    const [requestError, setRequestError] = useState('');
    const [complete, setComplete] = useState(false);
    const loginFirstRef = useRef(null);
    const requestFirstRef = useRef(null);
    const successRef = useRef(null);
    const previousPath = useRef(pathname);
    const dispatch = useDispatch();
    const navigate = useNavigate();
    const loginForm = useForm({
        resolver: zodResolver(loginSchema),
        defaultValues: { username: '', password: '' },
    });
    const requestForm = useForm({
        resolver: zodResolver(requestSchema),
        defaultValues: { username: '', display_name: '', email: '', password: '', confirm: '' },
    });

    useEffect(() => {
        if (previousPath.current !== pathname && !isLoading && !isAuthenticated) {
            (isSignUp ? (complete ? successRef : requestFirstRef) : loginFirstRef).current?.focus();
        }
        previousPath.current = pathname;
    }, [pathname, isSignUp, complete, isLoading, isAuthenticated]);

    useEffect(() => {
        if (complete && isSignUp) successRef.current?.focus();
    }, [complete, isSignUp]);

    function switchTo(signUp) {
        navigate(`${signUp ? routesConfig.request_account : routesConfig.login}${query}`, { replace: true });
    }

    async function onLogin(values) {
        setLoginError('');
        try {
            await login(values).unwrap();
            dispatch(apiSlice.util.resetApiState());
            navigate(destination, { replace: true });
        } catch (failure) {
            setLoginError(authErrorMessage(failure));
        }
    }

    async function onGuest() {
        setLoginError('');
        try {
            await guestLogin().unwrap();
            dispatch(apiSlice.util.resetApiState());
            navigate(destination, { replace: true });
        } catch (failure) {
            setLoginError(authErrorMessage(failure));
        }
    }

    async function onRequest(values) {
        setRequestError('');
        try {
            await requestAccount({
                username: values.username,
                display_name: values.display_name,
                email: values.email,
                password: values.password,
            }).unwrap();
            setComplete(true);
        } catch (failure) {
            setRequestError(authErrorMessage(failure));
        }
    }

    if (isLoading) {
        return <main className="auth-page flex min-h-dvh items-center justify-center text-[#c4c3ca]" role="status">Checking session...</main>;
    }
    if (isAuthenticated) return <Navigate to={destination} replace />;

    return (
        <main className="auth-page relative flex min-h-dvh flex-col items-center justify-center overflow-x-hidden px-4 py-6 text-[#c4c3ca]">
            <AuthSnowfall />
            <div className="relative z-10 flex w-full max-w-[440px] flex-col">
                <Link to={routesConfig.homepage} className={`${linkButtonClassName} mb-5 inline-flex items-center gap-2 self-start`}>
                    <ArrowLeft aria-hidden="true" className="h-4 w-4" /> Back to app
                </Link>

                <div className="flex items-center justify-center">
                    <button type="button" aria-pressed={!isSignUp} onClick={() => switchTo(false)}
                        className={`${switchLabelClassName} ${isSignUp ? 'text-[#c4c3ca]/60 hover:text-[#ffeba7]' : 'text-[#f4f3f5]'}`}>
                        Log In
                    </button>
                    <button type="button" aria-pressed={isSignUp} onClick={() => switchTo(true)}
                        className={`${switchLabelClassName} ${isSignUp ? 'text-[#f4f3f5]' : 'text-[#c4c3ca]/60 hover:text-[#ffeba7]'}`}>
                        Sign Up
                    </button>
                </div>

                <button type="button" role="switch"
                    aria-checked={isSignUp}
                    aria-label={isSignUp ? 'Switch to log in' : 'Switch to sign up'}
                    onClick={() => switchTo(!isSignUp)}
                    className="relative mx-auto my-3 block h-4 w-[60px] cursor-pointer rounded-lg border-0 bg-[#ffeba7] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#ffeba7]">
                    <span aria-hidden="true"
                        className={`auth-star-dot absolute -left-2.5 -top-2.5 grid h-9 w-9 place-items-center rounded-full bg-[#102770] text-[#ffeba7] transition-transform duration-500 motion-reduce:transition-none ${isSignUp ? 'translate-x-[44px] -rotate-[270deg]' : ''}`}>
                        <ArrowUpLeft className="h-5 w-5" />
                    </span>
                </button>

                <div className="auth-card-3d mt-6">
                    <div className={`auth-card-3d__wrapper ${isSignUp ? 'auth-card-3d__wrapper--flipped' : ''}`}>
                        <section
                            aria-hidden={isSignUp}
                            inert={isSignUp ? '' : undefined}
                            className="auth-face auth-planks"
                        >
                            <div className="auth-scroll absolute inset-0 flex flex-col overflow-y-auto px-6 py-6 sm:px-9">
                                <h2 className="mb-6 text-center text-[1.625rem] font-semibold text-[#f4f3f5]">Log In</h2>
                                <Form {...loginForm}>
                                    <form onSubmit={loginForm.handleSubmit(onLogin)} className="space-y-2.5" noValidate>
                                        <AuthField form={loginForm} name="username" label="Username" placeholder="Your username" autoComplete="username" icon={UserRound} inputRef={loginFirstRef} />
                                        <AuthField form={loginForm} name="password" label="Password" placeholder="Your password" type="password" autoComplete="current-password" icon={LockKeyhole} />
                                        {loginError && <p role="alert" className="text-sm text-[#ffb4ad]">{loginError}</p>}
                                        <div className="flex justify-center pt-3">
                                            <button type="submit" disabled={loggingIn} className={actionClassName}>
                                                {loggingIn ? 'Submitting...' : 'Submit'}
                                            </button>
                                        </div>
                                    </form>
                                </Form>
                                <div className="mt-7 flex flex-col items-center gap-3 text-center">
                                    <button type="button" disabled={guestLoggingIn} onClick={onGuest} className={linkButtonClassName}>
                                        {guestLoggingIn ? 'Entering...' : 'Continue as Guest (view only)'}
                                    </button>
                                    <button type="button" onClick={() => switchTo(true)} className={linkButtonClassName}>
                                        Need access? Request an account
                                    </button>
                                </div>
                            </div>
                        </section>

                        <section
                            aria-hidden={!isSignUp}
                            inert={!isSignUp ? '' : undefined}
                            className="auth-face auth-face--back auth-planks"
                        >
                            <div className="auth-scroll absolute inset-0 flex flex-col overflow-y-auto px-6 py-6 sm:px-9">
                                {complete ? (
                                    <div role="status" className="space-y-5 text-center">
                                        <div className="mx-auto flex size-14 items-center justify-center rounded-full bg-[#ffeba7]/15">
                                            <CheckCircle2 aria-hidden="true" className="h-8 w-8 text-[#ffeba7]" />
                                        </div>
                                        <h2 className="text-[1.625rem] font-semibold text-[#f4f3f5]">Request received</h2>
                                        <p className="text-sm leading-6 text-[#c4c3ca]">An admin must approve your account before you can log in and edit.</p>
                                        <button ref={successRef} type="button" onClick={() => switchTo(false)} className={actionClassName}>
                                            Log In
                                        </button>
                                    </div>
                                ) : (
                                    <>
                                        <h2 className="text-center text-[1.625rem] font-semibold text-[#f4f3f5]">Sign Up</h2>
                                        <p className="mb-5 mt-2 text-center text-sm leading-6 text-[#c4c3ca]">
                                            Request access. An admin reviews new accounts before editing is enabled.
                                        </p>
                                        <Form {...requestForm}>
                                            <form onSubmit={requestForm.handleSubmit(onRequest)} className="space-y-2.5" noValidate>
                                                <AuthField form={requestForm} name="username" label="Username" placeholder="Your username" autoComplete="username" icon={UserRound} inputRef={requestFirstRef} />
                                                <AuthField form={requestForm} name="display_name" label="Display name" placeholder="Your full name" autoComplete="name" icon={UserRound} />
                                                <AuthField form={requestForm} name="email" label="Email" placeholder="Your email" type="email" autoComplete="email" icon={AtSign} />
                                                <AuthField form={requestForm} name="password" label="Password" placeholder="Your password" type="password" autoComplete="new-password" icon={LockKeyhole} />
                                                <AuthField form={requestForm} name="confirm" label="Confirm password" placeholder="Confirm password" type="password" autoComplete="new-password" icon={LockKeyhole} />
                                                {requestError && <p role="alert" className="text-sm text-[#ffb4ad]">{requestError}</p>}
                                                <div className="flex justify-center pt-2">
                                                    <button type="submit" disabled={requesting} className={actionClassName}>
                                                        {requesting ? 'Sending...' : 'Request account'}
                                                    </button>
                                                </div>
                                            </form>
                                        </Form>
                                        <div className="mt-5 flex justify-center">
                                            <button type="button" onClick={() => switchTo(false)} className={linkButtonClassName}>
                                                Already approved? Log in
                                            </button>
                                        </div>
                                    </>
                                )}
                            </div>
                        </section>
                    </div>
                </div>
            </div>
        </main>
    );
}
