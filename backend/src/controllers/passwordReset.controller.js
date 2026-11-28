const service = require('../services/passwordReset.service');

const forgotPassword = async (req, res) => {
  try {
    await service.requestReset({ email: req.body.email });
  } catch {
    // log it, but never tell the client (prevents email enumeration)
    console.error('Password recovery request failed');
  }

  return res.status(200).json({
    message: 'If an account exists for this email, a reset link has been sent.',
  });
};

const resetFailure = (error, res, details) => {
  if (error instanceof service.InvalidResetLink) {
    return res.status(400).json({ ...details, message: error.message });
  }
  console.error('Password recovery service unavailable');
  return res
    .status(503)
    .json({ ...details, message: 'Password recovery is temporarily unavailable' });
};

const verifyResetToken = async (req, res) => {
  try {
    await service.verifyToken({ token: req.body.token });
    return res.status(200).json({ valid: true });
  } catch (error) {
    return resetFailure(error, res, { valid: false });
  }
};

const resetPassword = async (req, res) => {
  try {
    await service.resetPassword({
      token: req.body.token,
      password: req.body.password,
    });
    return res.status(200).json({ message: 'Password has been reset successfully' });
  } catch (error) {
    return resetFailure(error, res);
  }
};

module.exports = { forgotPassword, verifyResetToken, resetPassword };
