function bindPostTitle(input) {
    const field = input.closest('.post-title-field');
    const count = field.querySelector('output');
    const error = field.querySelector('.invalid-feedback');
    function update(validate) {
        const title = input.value.trim();
        count.textContent = `${input.value.length} / ${input.maxLength}`;
        const issue = !title ? '请填写标题' : Array.from(title).length < 2 ? '标题至少需要 2 个字' :
            input.value.length > input.maxLength ? `标题不能超过 ${input.maxLength} 个字` : '';
        error.textContent = validate ? issue : '';
        input.classList.toggle('is-invalid', !!error.textContent);
        input.setAttribute('aria-invalid', String(!!error.textContent));
        return !issue;
    }
    input.addEventListener('input', () => update(!!error.textContent));
    update(false);
    input.validateTitle = () => {
        if (update(true)) return true;
        input.focus();
        return false;
    };
}
