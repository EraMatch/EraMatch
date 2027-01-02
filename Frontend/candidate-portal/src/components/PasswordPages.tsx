import { useState, type FormEvent, type ReactNode } from 'react';
import { Loader2 } from 'lucide-react';
import { Link, useSearchParams } from 'react-router-dom';
import { authService } from '../services/auth.service';
import { passwordProblem } from '../utils/password';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { Label } from './ui/label';
import { Logo } from './ui/Logo';

function Card({ title, hint, children }: { title: string; hint: string; children: ReactNode }) {
    return (
        <div className="min-h-screen flex items-center justify-center" style={{ backgroundColor: '#EDF0F8' }}>
            <div className="w-full max-w-lg px-6">
                <div className="text-center mb-8">
                    <Logo size="lg" className="justify-center" />
                </div>
                <div className="bg-white rounded-lg shadow-lg p-8">
                    <div className="text-center mb-8">
                        <h1 className="text-gray-700 mb-2">{title}</h1>
                        <p className="text-gray-500">{hint}</p>
                    </div>
                    {children}
                    <p className="mt-6 text-sm text-center">
                        <Link to="/login" className="text-indigo-600 hover:underline">Back to login</Link>
                    </p>
                </div>
            </div>
        </div>
    );
}

function Problem({ text }: { text: string }) {
    if (!text) return null;
    return <div role="alert" className="mb-4 p-3 bg-red-50 border border-red-200 rounded-lg text-red-600 text-sm">{text}</div>;
}

function Submit({ busy, label }: { busy: boolean; label: string }) {
    return (
        <Button type="submit" disabled={busy} className="w-full text-white rounded-full flex items-center justify-center gap-2" style={{ backgroundColor: '#6366F1' }}>
            {busy && <Loader2 className="w-4 h-4 animate-spin" />}
            {label}
        </Button>
    );
}

/** runs one request and keeps its state: busy, the problem to show, and whether it worked. */
function useRequest() {
    const [state, setState] = useState({ busy: false, problem: '', done: false });
    const run = async (request: () => Promise<void>) => {
        setState({ busy: true, problem: '', done: false });
        try {
            await request();
            setState({ busy: false, problem: '', done: true });
        } catch (error) {
            setState({ busy: false, problem: (error as Error).message, done: false });
        }
    };
    const refuse = (problem: string) => setState({ busy: false, problem, done: false });
    return { ...state, run, refuse };
}

export function ForgotPasswordPage() {
    const [email, setEmail] = useState('');
    const { busy, problem, done, run } = useRequest();

    if (done) {
        return (
            <Card title="Check your email" hint="If we know this address, a link to set a new password is on its way. It works once, for 15 minutes.">
                {null}
            </Card>
        );
    }
    const submit = (event: FormEvent) => {
        event.preventDefault();
        void run(() => authService.forgotPassword(email.trim()));
    };
    return (
        <Card title="Forgot password" hint="Enter the email you applied with.">
            <Problem text={problem} />
            <form onSubmit={submit} className="space-y-6">
                <div className="space-y-2">
                    <Label htmlFor="email" className="text-gray-700">Email</Label>
                    <Input id="email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required disabled={busy} />
                </div>
                <Submit busy={busy} label="Send link" />
            </form>
        </Card>
    );
}

export function ResetPasswordPage() {
    const [params] = useSearchParams();
    const token = params.get('token') ?? '';
    const [password, setPassword] = useState('');
    const [again, setAgain] = useState('');
    const { busy, problem, done, run, refuse } = useRequest();

    if (done) return <Card title="Password changed" hint="You can log in with your new password now.">{null}</Card>;
    if (!token) {
        return (
            <Card title="This link is not complete" hint="Open the link from the email again, or ask for a new one.">
                <p className="text-sm text-center"><Link to="/forgot-password" className="text-indigo-600 hover:underline">Ask for a new link</Link></p>
            </Card>
        );
    }
    const submit = (event: FormEvent) => {
        event.preventDefault();
        const wrong = passwordProblem(password, again);
        if (wrong) refuse(wrong);
        else void run(() => authService.resetPassword(token, password));
    };
    return (
        <Card title="Set a new password" hint="Use at least 8 characters.">
            <Problem text={problem} />
            <form onSubmit={submit} className="space-y-6">
                <div className="space-y-2">
                    <Label htmlFor="password" className="text-gray-700">New password</Label>
                    <Input id="password" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} required disabled={busy} />
                </div>
                <div className="space-y-2">
                    <Label htmlFor="again" className="text-gray-700">New password again</Label>
                    <Input id="again" type="password" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} required disabled={busy} />
                </div>
                <Submit busy={busy} label="Save password" />
            </form>
        </Card>
    );
}
