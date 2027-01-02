/** the same limits as the server. returns what is wrong, or an empty text. */
export function passwordProblem(password: string, again: string): string {
    if (password.length < 8) return 'Use at least 8 characters.';
    if (new TextEncoder().encode(password).length > 72) return 'The password is too long.';
    if (password !== again) return 'The two passwords are not the same.';
    return '';
}
