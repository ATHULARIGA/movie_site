from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, SelectField, TextAreaField, IntegerField, SubmitField
from wtforms.validators import DataRequired, Email, Length


class LoginForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired()])
    password = PasswordField('Password', validators=[DataRequired()])
    submit = SubmitField('Login')


class RegisterForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired(), Length(min=4, max=20)])
    email = StringField('Email', validators=[DataRequired(), Email()])
    password = PasswordField('Password', validators=[DataRequired(), Length(min=6)])
    submit = SubmitField('Register')


class MovieForm(FlaskForm):
    title = StringField('Title', validators=[DataRequired()])
    year = IntegerField('Year', validators=[DataRequired()])
    genre = StringField('Genre', validators=[DataRequired()])
    description = TextAreaField('Description', validators=[DataRequired()])
    poster_url = StringField('Poster URL')
    media_type = SelectField(
        'Type',
        choices=[('movie', 'Movie'), ('tv', 'TV Show'), ('anime', 'Anime')],
        default='movie',
    )
    download_url = StringField('Download URL (Optional)')
    submit = SubmitField('Add Movie')


class SearchForm(FlaskForm):
    query = StringField('Search Movies', validators=[DataRequired()])
    submit = SubmitField('Search')
