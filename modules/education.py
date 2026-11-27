"""Ejercicios aritméticos locales y reproducibles."""
from random import Random
from secrets import randbelow

from modules.sessions import number

OPERATIONS = ('suma', 'resta', 'multiplicacion')


def arithmetic(payload, config):
    action = payload.get('action', 'generate')
    operation = payload.get('operation', 'suma')
    if operation not in OPERATIONS or action not in ('generate', 'check'):
        raise ValueError('Acción u operación desconocida')
    difficulty = number(payload.get('difficulty', 1), 1, 4)
    seed = payload.get('seed')
    if seed is None and action == 'generate':
        seed = randbelow(2**32)
    seed = number(seed, 0, 2**32-1)
    random = Random(seed)
    bound = 10**difficulty - 1
    a, b = random.randint(1, bound), random.randint(1, bound)
    symbol, answer = {'suma': ('+', a+b), 'resta': ('−', a-b),
                      'multiplicacion': ('×', a*b)}[operation]
    if action == 'check':
        response = number(payload['answer'], -bound**2-2, bound**2+2)
        return {'correcta': response == answer}
    return {'ejercicio': f'{a} {symbol} {b}', 'seed': seed,
            'operation': operation, 'difficulty': difficulty}
