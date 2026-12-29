// Match the current UserCreate/LoginRequest payload rules. Email syntax remains server-validated.
export function authErrors(form,mode) {
  const errors={},length=text=>Array.from(text).length;
  if(mode==='register'){
    const name=form.name.trim(),username=form.username.trim();
    if(!name)errors.name='Enter your full name; spaces alone are not a name.';
    else if(length(name)>100)errors.name='Full name must have at most 100 characters.';
    if(length(username)<3)errors.username='Username must have at least 3 characters.';
    else if(length(username)>30)errors.username='Username must have at most 30 characters.';
    else if(!/^[a-z0-9_]+$/.test(username))errors.username='Username can contain only lowercase letters, numbers and underscores.';
  }
  if(!form.email.trim())errors.email='Enter your email address.';
  const minimum=mode==='register'?8:1;
  if(length(form.password)<minimum)errors.password=mode==='register'?'Password must have at least 8 characters.':'Enter your password.';
  else if(length(form.password)>128)errors.password='Password must have at most 128 characters.';
  return errors;
}
