const crypto = require('crypto');
const bcrypt = require('bcrypt');

const BusinessOwner = require('../models/businessOwner.model');
const PasswordReset = require('../models/passwordReset.model');
const { sendMail } = require('../utils/mailer');
const { resetPasswordEmail } = require('../utils/emailTemplates/resetPassword.template');
const { appOrigin } = require('../utils/browserSession');
const mongoose = require('mongoose');

const TTL_MINUTES = Number(process.env.RESET_TOKEN_TTL_MINUTES) || 30;

const hashToken = (token) => crypto.createHash('sha256').update(token).digest('hex');

// Always resolves without revealing whether the email exists.
const requestReset = async ({ email }) => {
  const account = await BusinessOwner.findOne({ email, status: 'active' }).select(
    'name +tokenVersion',
  );
  if (!account) return;

  const token = crypto.randomBytes(32).toString('hex');
  // The owner's immutable ID gives concurrent requests a single reset record.
  await PasswordReset.findOneAndUpdate(
    { _id: account._id },
    {
      email,
      tokenVersion: account.tokenVersion ?? 0,
      tokenHash: hashToken(token),
      expiresAt: new Date(Date.now() + TTL_MINUTES * 60 * 1000),
    },
    { upsert: true, runValidators: true },
  );

  const resetUrl = `${appOrigin()}/#/reset?token=${token}`;
  const { subject, html, text } = resetPasswordEmail({
    name: account.name,
    resetUrl,
    expiresInMinutes: TTL_MINUTES,
  });

  await sendMail({ to: email, subject, html, text });
};

class InvalidResetLink extends Error {
  constructor() {
    super('Reset link is invalid or has expired');
  }
}

const currentOwner = (reset) => ({
  _id: reset._id,
  email: reset.email,
  tokenVersion: reset.tokenVersion === 0 ? { $in: [0, null] } : reset.tokenVersion,
  status: 'active',
});

const liveToken = (token) => ({
  tokenHash: hashToken(token),
  expiresAt: { $gt: new Date() },
  tokenVersion: { $exists: true },
});

const verifyToken = async ({ token }) => {
  const reset = await PasswordReset.findOne(liveToken(token)).lean();
  if (!reset || !(await BusinessOwner.exists(currentOwner(reset)))) throw new InvalidResetLink();
};

const resetPassword = async ({ token, password }) => {
  await verifyToken({ token });
  const passwordHash = await bcrypt.hash(password, 10);
  await mongoose.connection.transaction(async (session) => {
    const reset = await PasswordReset.findOneAndDelete(liveToken(token), { session });
    if (!reset) throw new InvalidResetLink();
    const updated = await BusinessOwner.updateOne(
      currentOwner(reset),
      { $set: { passwordHash, passwordChangedAt: new Date() }, $inc: { tokenVersion: 1 } },
      { session },
    );
    if (!updated.matchedCount) throw new InvalidResetLink();
    await require('./session.service').revokeAll(reset._id, null, session);
    await require('../models/emailChange.model').deleteOne({ ownerId: reset._id }, { session });
  });
};

module.exports = { requestReset, verifyToken, resetPassword, InvalidResetLink };
